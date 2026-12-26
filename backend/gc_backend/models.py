import json
from datetime import datetime, timezone

from .database import db
from .services.html_sanitize import sanitize_html_fragment


class Zone(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    description = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    # Zone technique, absente de l'arbre par défaut : aujourd'hui la zone « Amis »,
    # qui accumule les caches importées pour cartographier les trouvailles des amis
    # et n'a pas à encombrer la navigation. `GET /api/zones?include_hidden=true`
    # la fait réapparaître.
    is_hidden = db.Column(db.Boolean, default=False, index=True)
    # Dossier : une « superzone » qui ne porte aucune géocache en propre et montre
    # celles de ses zones membres (`ZoneFolderMember`). Il partage l'espace
    # d'identifiants des zones, donc tout ce qui lit « les caches de la zone N »
    # passe par `services/zone_scope.py` et vaut aussi pour un dossier.
    is_folder = db.Column(db.Boolean, default=False, index=True)
    # Relation many-to-many avec Geocache (à implémenter plus tard)
    # geocaches = db.relationship('Geocache', secondary='geocache_zone', back_populates='zones')

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'is_hidden': bool(self.is_hidden),
            'is_folder': bool(self.is_folder),
            'geocaches_count': len(self.geocaches) if hasattr(self, 'geocaches') and self.geocaches else 0,
        }


class ZoneFolderMember(db.Model):
    """
    Appartenance d'une zone à un dossier (`Zone.is_folder`).

    Une zone peut être rangée dans plusieurs dossiers ; un dossier ne contient que
    des zones, jamais un autre dossier.
    """
    __tablename__ = 'zone_folder_member'

    folder_id = db.Column(db.Integer, db.ForeignKey('zone.id', ondelete='CASCADE'), primary_key=True)
    zone_id = db.Column(db.Integer, db.ForeignKey('zone.id', ondelete='CASCADE'), primary_key=True, index=True)


class AppConfig(db.Model):
    key = db.Column(db.String(100), primary_key=True)
    value = db.Column(db.Text)

    @staticmethod
    def get_value(key: str, default: str | None = None) -> str | None:
        entry = db.session.get(AppConfig, key)
        return entry.value if entry is not None else default

    @staticmethod
    def set_value(key: str, value: str | None) -> None:
        entry = db.session.get(AppConfig, key)
        if entry is None:
            entry = AppConfig(key=key, value=value)
            db.session.add(entry)
        else:
            entry.value = value


class FriendFind(db.Model):
    """
    « Cet ami a trouvé cette cache », sans limite de date.

    Deux sources alimentent cette table (cf. documentation/amis-geocaching-technique.md) :
    - le **complément du filtre `nfb`** de la recherche web, qui donne d'un coup
      toutes les trouvailles d'un ami sur une zone, quel que soit leur âge ;
    - les **logs d'amis** relevés au rafraîchissement des logs d'une cache.

    On stocke le code GC plutôt qu'une clé étrangère : une cache trouvée par un
    ami n'est pas forcément (encore) importée dans GeoApp.
    """
    __tablename__ = 'friend_find'

    id = db.Column(db.Integer, primary_key=True)
    friend_username = db.Column(db.String(150), nullable=False, index=True)
    gc_code = db.Column(db.String(30), nullable=False, index=True)
    # Une ou plusieurs preuves, séparées par des virgules (ex. "activity,zone_search").
    # `store_finds()` n'ajoute que sa propre preuve à l'ensemble existant, et ne
    # supprime la ligne que si plus aucune source ne la confirme (services/geocaching_friend_finds.py).
    source = db.Column(db.String(60), nullable=False, default='zone_search')

    # Métadonnées relevées **au moment de la déduction** : la recherche de
    # référence (`trouvées = référence − complément`) renvoie déjà les
    # coordonnées, le nom et le type de chaque cache de la boîte. Les stocker ici
    # rend la carte des trouvailles instantanée et hors ligne, au lieu d'attendre
    # un import complet (une requête par cache). Nulles pour les lignes créées
    # avant cette colonne, ou issues des logs d'une cache (`source='cache_logs'`,
    # dont les coordonnées viennent de la jointure avec `Geocache`).
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    cache_name = db.Column(db.String(255))
    cache_type = db.Column(db.String(100))

    first_seen_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    last_seen_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        db.UniqueConstraint('friend_username', 'gc_code', name='unique_find_per_friend'),
    )

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'friend_username': self.friend_username,
            'gc_code': self.gc_code,
            'source': self.source,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'cache_name': self.cache_name,
            'cache_type': self.cache_type,
            'first_seen_at': self.first_seen_at.isoformat() if self.first_seen_at else None,
        }


class FriendZoneScan(db.Model):
    """
    Mémoire des analyses « qui a trouvé quoi » sur une zone.

    Sans cette table, « absent de ``friend_find`` » est indiscernable de
    « jamais analysé » : un re-scan repaginerait intégralement la boîte pour
    chaque ami, même ceux dont on sait déjà qu'ils n'ont rien trouvé la
    semaine précédente. Ici, on enregistre le résultat de chaque scan (ami ×
    zone), ce qui permet :

    - d'afficher « vérifié le 12/08, 0/43 » à côté de chaque ami ;
    - de ne re-scanner que les amis dont le scan est ancien ou dont la boîte a
      changé (``box_signature``) ;
    - de reprendre un scan interrompu (429) sans tout reprendre depuis le
      début.
    """
    __tablename__ = 'friend_zone_scan'

    id = db.Column(db.Integer, primary_key=True)
    friend_username = db.Column(db.String(150), nullable=False, index=True)
    zone_id = db.Column(db.Integer, nullable=False, index=True)

    # Signature de la boîte englobante au moment du scan : si des caches sont
    # ajoutées à la zone, la boîte change et le scan est considéré comme obsolète.
    box_signature = db.Column(db.String(100))

    # Compteurs relevés au moment du scan, pour l'affichage sans re-scanner.
    baseline_total = db.Column(db.Integer, default=0)
    found_count = db.Column(db.Integer, default=0)
    zone_matches = db.Column(db.Integer, default=0)
    truncated = db.Column(db.Boolean, default=False)

    scanned_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        db.UniqueConstraint('friend_username', 'zone_id', name='unique_scan_per_friend_zone'),
    )

    def to_dict(self) -> dict:
        return {
            'friend_username': self.friend_username,
            'zone_id': self.zone_id,
            'box_signature': self.box_signature,
            'baseline_total': self.baseline_total,
            'found_count': self.found_count,
            'zone_matches': self.zone_matches,
            'truncated': bool(self.truncated),
            'scanned_at': self.scanned_at.isoformat() if self.scanned_at else None,
        }


class FriendScanCoverage(db.Model):
    """
    « L'absence de trouvaille de cet ami sur cette cache a été vérifiée à telle date. »

    La couverture est **par cache**, pas par zone : une vérification faite via
    n'importe quelle analyse (recherche par zone ou logbook) vaut pour cette
    cache partout. C'est ce qui permet à la matrice ami × cache d'afficher
    « non trouvée » sur un périmètre de sortie sans exiger une analyse de la
    zone entière, et ce qui évite qu'un scan de périmètre rende « obsolète »
    le reste de la zone (l'ancienne signature de boîte de ``friend_zone_scan``
    ne savait pas dire quelles caches le scan couvrait).

    Une ligne n'est écrite que pour les scans **fiables** : un scan tronqué
    (pagination plafonnée, 429) ne prouve rien sur les caches qu'il n'a pas
    vues, et le logbook n'écrit que les caches dont la vérification a abouti.
    Les trouvailles positives, elles, vivent dans ``friend_find`` — cette table
    ne sert qu'à donner un sens aux absences.

    La fraîcheur n'est pas stockée : elle se calcule à la lecture en comparant
    ``scanned_at`` à ``DEFAULT_SCAN_FRESHNESS_HOURS``.
    """
    __tablename__ = 'friend_scan_coverage'

    id = db.Column(db.Integer, primary_key=True)
    friend_username = db.Column(db.String(150), nullable=False, index=True)
    gc_code = db.Column(db.String(30), nullable=False, index=True)
    scanned_at = db.Column(db.DateTime, nullable=False,
                           default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        db.UniqueConstraint('friend_username', 'gc_code', name='unique_coverage_per_friend_cache'),
    )

    def to_dict(self) -> dict:
        return {
            'friend_username': self.friend_username,
            'gc_code': self.gc_code,
            'scanned_at': self.scanned_at.isoformat() if self.scanned_at else None,
        }


class FriendActivity(db.Model):
    """
    Un log d'un ami, capturé depuis le flux d'activité de geocaching.com.

    Le flux distant est plafonné (~100 entrées, ~2 mois) : cette table accumule
    localement les synchronisations successives pour constituer un historique
    plus profond. `log_reference_code` (GLxxxxx) est la clé de déduplication.
    """
    __tablename__ = 'friend_activity'

    id = db.Column(db.Integer, primary_key=True)
    log_reference_code = db.Column(db.String(30), nullable=False, unique=True, index=True)
    activity_type = db.Column(db.Integer, nullable=False, default=2, index=True)

    author_username = db.Column(db.String(150), nullable=False, index=True)
    author_reference_code = db.Column(db.String(30))
    author_avatar_url = db.Column(db.String(500))
    # Le flux « communauté » de geocaching.com mélange mes logs et ceux de mes
    # amis : on marque les miens à la synchro pour pouvoir les masquer sans
    # avoir à connaître l'utilisateur connecté au moment de la lecture.
    is_self = db.Column(db.Boolean, default=False, index=True)

    log_type_id = db.Column(db.Integer, index=True)
    log_date = db.Column(db.DateTime, index=True)
    created_date = db.Column(db.DateTime)
    note = db.Column(db.Text)

    cache_name = db.Column(db.String(255))
    cache_reference_code = db.Column(db.String(30), index=True)
    cache_type_id = db.Column(db.Integer)
    container_type_id = db.Column(db.Integer)
    difficulty = db.Column(db.Float)
    terrain = db.Column(db.Float)

    favorite_points = db.Column(db.Integer)
    image_count = db.Column(db.Integer)
    is_premium = db.Column(db.Boolean, default=False)
    is_archived = db.Column(db.Boolean, default=False)
    is_favorited = db.Column(db.Boolean, default=False)

    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    location_name = db.Column(db.String(255))

    is_condensed = db.Column(db.Boolean, default=False)
    condensed_count = db.Column(db.Integer, default=0)
    action_url = db.Column(db.String(500))

    first_seen_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    last_seen_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'log_reference_code': self.log_reference_code,
            'activity_type': self.activity_type,
            'author_username': self.author_username,
            'author_reference_code': self.author_reference_code,
            'author_avatar_url': self.author_avatar_url,
            'is_self': bool(self.is_self),
            'log_type_id': self.log_type_id,
            'log_date': self.log_date.isoformat() if self.log_date else None,
            'created_date': self.created_date.isoformat() if self.created_date else None,
            'note': self.note,
            'cache_name': self.cache_name,
            'cache_reference_code': self.cache_reference_code,
            'cache_type_id': self.cache_type_id,
            'container_type_id': self.container_type_id,
            'difficulty': self.difficulty,
            'terrain': self.terrain,
            'favorite_points': self.favorite_points,
            'image_count': self.image_count,
            'is_premium': self.is_premium,
            'is_archived': self.is_archived,
            'is_favorited': self.is_favorited,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'location_name': self.location_name,
            'is_condensed': self.is_condensed,
            'condensed_count': self.condensed_count,
            'action_url': self.action_url,
            'first_seen_at': self.first_seen_at.isoformat() if self.first_seen_at else None,
        }




class OutingPlan(db.Model):
    """
    Le rapport de préparation de sortie, sorti du chat et rendu exploitable.

    Le rapport vit d'abord dans une conversation : il s'y perd dès qu'on la referme, et
    rien d'autre dans GeoApp ne peut le lire. Cette table en garde la partie structurée
    (checklist, alertes, drapeaux par cache) plus le texte complet, ce qui autorise le
    panneau cochable, les badges dans les tables et l'export Markdown.

    Clé métier : ``(zone_name, outing_date)`` — la même que le titre de session du chat.
    Deux analyses de la même sortie écrasent donc le même plan au lieu d'empiler des
    doublons, exactement comme elles reprennent la même conversation. L'état coché
    (``checked``) survit à cet écrasement pour les lignes dont la clé n'a pas bougé :
    relancer l'analyse ne doit pas vider un sac à moitié fait.

    ``payload`` et ``gc_codes`` sont du JSON stocké en texte : SQLite n'a rien à
    requêter là-dedans, et le plan est toujours lu en entier.
    """
    __tablename__ = 'outing_plan'

    id = db.Column(db.Integer, primary_key=True)

    # '' est une valeur légitime : le bouton du log-editor n'a pas de zone à nommer.
    zone_name = db.Column(db.String(150), nullable=False, default='')
    outing_date = db.Column(db.String(10), nullable=False, index=True)

    gc_codes = db.Column(db.Text)
    payload = db.Column(db.Text, nullable=False)
    markdown = db.Column(db.Text)
    checked = db.Column(db.Text)

    # 'tool' quand le modèle a appelé save_outing_plan, 'parsed' quand le front a repêché
    # le bloc JSON dans la réponse. Sert au diagnostic : si tout arrive en 'parsed', c'est
    # que le tool n'est pas exposé ou que le modèle l'ignore.
    source = db.Column(db.String(20), default='tool')
    model_name = db.Column(db.String(120))

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        db.UniqueConstraint('zone_name', 'outing_date', name='unique_plan_per_zone_date'),
    )

    def to_dict(self, include_markdown: bool = True) -> dict:
        def _load(raw, fallback):
            if not raw:
                return fallback
            try:
                return json.loads(raw)
            except (TypeError, ValueError):
                return fallback

        data = {
            'id': self.id,
            'zone_name': self.zone_name or '',
            'outing_date': self.outing_date,
            'gc_codes': _load(self.gc_codes, []),
            'plan': _load(self.payload, {}),
            'checked': _load(self.checked, []),
            'source': self.source or 'tool',
            'model_name': self.model_name,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_markdown:
            data['markdown'] = self.markdown or ''
        return data


class Trackable(db.Model):
    """
    Un trackable (Travel Bug, geocoin…) connu de GeoApp.

    Deux usages : le cache local de mon inventaire (``in_my_inventory``), rafraîchi
    depuis Geocaching.com à la demande, et la mémoire de ce que j'ai fait du TB au
    dernier log de cache (``last_cache_log_action``), qui sert de valeur par défaut
    au log suivant, comme chez c:geo.

    ``tracking_code`` est le code secret gravé sur le TB : il permet de le loguer.
    Il ne quitte jamais le backend (``to_dict`` ne l'expose pas).

    ``brand`` vaut 'gc' : la colonne existe pour accueillir GeoKrety sans migration.
    """
    __tablename__ = 'trackable'

    id = db.Column(db.Integer, primary_key=True)
    reference_code = db.Column(db.String(20), nullable=False, unique=True, index=True)
    brand = db.Column(db.String(20), nullable=False, default='gc')

    name = db.Column(db.String(255))
    icon_url = db.Column(db.String(500))
    tracking_code = db.Column(db.String(30))
    type_id = db.Column(db.Integer)
    type_name = db.Column(db.String(255))

    owner_username = db.Column(db.String(150))
    owner_reference_code = db.Column(db.String(30))
    holder_username = db.Column(db.String(150))
    current_geocache_code = db.Column(db.String(20), index=True)
    current_geocache_name = db.Column(db.String(255))

    goal_html = db.Column(db.Text)
    released_at = db.Column(db.String(40))
    origin = db.Column(db.String(255))
    distance_km = db.Column(db.Float)

    is_missing = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True)
    is_locked = db.Column(db.Boolean, default=False)
    allowed_to_be_collected = db.Column(db.Boolean, default=False)

    in_my_inventory = db.Column(db.Boolean, default=False, index=True)
    # 'visit', 'drop' ou 'none' : action choisie au dernier log de cache.
    last_cache_log_action = db.Column(db.String(10))
    last_cache_log_action_at = db.Column(db.DateTime)

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    def to_list_dict(self) -> dict:
        """
        Version « liste » : juste ce qu'il faut pour afficher, filtrer et trier
        une ligne d'inventaire. Les champs riches (objectif HTML, localisation,
        distances, drapeaux…) restent dans ``to_dict()``, réservé à la fiche.
        """
        return {
            'reference_code': self.reference_code,
            'name': self.name,
            'icon_url': self.icon_url,
            'type_id': self.type_id,
            'type_name': self.type_name,
            # Filtrable côté liste (code, nom, type, propriétaire).
            'owner_username': self.owner_username,
            'has_tracking_code': bool(self.tracking_code),
            'last_cache_log_action': self.last_cache_log_action,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }

    def to_dict(self) -> dict:
        return {
            'reference_code': self.reference_code,
            'brand': self.brand or 'gc',
            'name': self.name,
            'icon_url': self.icon_url,
            'has_tracking_code': bool(self.tracking_code),
            'type_id': self.type_id,
            'type_name': self.type_name,
            'owner_username': self.owner_username,
            'owner_reference_code': self.owner_reference_code,
            'holder_username': self.holder_username,
            'current_geocache_code': self.current_geocache_code,
            'current_geocache_name': self.current_geocache_name,
            # Des lignes écrites avant l'assainissement à l'entrée peuvent porter
            # du markup actif : on re-assainit à la sortie, le contrat « HTML sûr »
            # vaut pour tout ce que l'API renvoie.
            'goal_html': sanitize_html_fragment(self.goal_html),
            'released_at': self.released_at,
            'origin': self.origin,
            'distance_km': self.distance_km,
            'is_missing': bool(self.is_missing),
            'is_active': self.is_active is not False,
            'is_locked': bool(self.is_locked),
            'allowed_to_be_collected': bool(self.allowed_to_be_collected),
            'in_my_inventory': bool(self.in_my_inventory),
            'last_cache_log_action': self.last_cache_log_action,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class GeocacheTrackable(db.Model):
    """
    Présence d'un trackable dans une cache, telle que Geocaching.com la déclare.

    Clé : les codes (GC, TB) plutôt que des clés étrangères, parce que la cache
    n'est pas forcément importée dans GeoApp. Les lignes d'une cache sont
    remplacées à chaque relevé de son inventaire.
    """
    __tablename__ = 'geocache_trackable'

    id = db.Column(db.Integer, primary_key=True)
    gc_code = db.Column(db.String(20), nullable=False, index=True)
    trackable_code = db.Column(db.String(20), nullable=False, index=True)
    seen_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        db.UniqueConstraint('gc_code', 'trackable_code', name='unique_trackable_per_geocache'),
    )


class GpsVisit(db.Model):
    """
    Une visite lue dans le ``geocache_visits.txt`` d'un GPS Garmin.

    Le GPS ne vide jamais ce fichier : cette table retient ce qui a déjà été
    traité, pour ne proposer à chaque branchement que les visites à loguer.
    Une ligne par ligne du fichier ; la réduction « une cache, un jour » se fait
    à la lecture (`garmin_visits.reduce_by_cache_day`).

    ``visited_at`` est en UTC naïf. ``occurrence`` distingue deux lignes
    identiques du fichier (deux visites sans code à la même minute).
    ``resolved_gc_code`` est le code choisi par l'utilisateur pour une visite
    sans code ; ``gc_code`` reste ce que le GPS a écrit.

    États : ``pending`` (à loguer), ``logged``, ``ignored``, ``history``
    (antérieure au point de départ choisi au premier import).
    Voir documentation/garmin-visites-technique.md.
    """
    __tablename__ = 'gps_visit'

    id = db.Column(db.Integer, primary_key=True)
    raw_code = db.Column(db.String(40), nullable=False, default='')
    gc_code = db.Column(db.String(20), index=True)
    visited_at = db.Column(db.DateTime, nullable=False, index=True)
    status_raw = db.Column(db.String(60), nullable=False, default='')
    occurrence = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(db.String(30), nullable=False)
    comment = db.Column(db.Text)
    state = db.Column(db.String(20), nullable=False, default='pending', index=True)

    resolved_gc_code = db.Column(db.String(20), index=True)
    # 'neighbours', 'my_finds' ou 'manual'.
    resolution_source = db.Column(db.String(20))
    log_reference_code = db.Column(db.String(64))
    nm_log_reference_code = db.Column(db.String(64))

    # geocache_logs.xml : décalage de l'heure locale (minutes) et secondes de la visite.
    utc_offset_minutes = db.Column(db.Integer)
    seconds = db.Column(db.Integer)
    # Position sur la trace du GPS à l'heure de la visite. ``position_source`` :
    # 'track', ou 'no_track' quand la trace a été cherchée sans succès (pas de nouvel essai).
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    position_source = db.Column(db.String(20))
    # « Vérifier sur Geocaching.com » : ma date de trouvaille lue sur la fiche (nulle si
    # pas trouvée) et l'heure de la vérification (nulle : jamais vérifiée).
    remote_found_on = db.Column(db.Date)
    remote_checked_at = db.Column(db.DateTime)

    imported_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        db.UniqueConstraint('raw_code', 'visited_at', 'status_raw', 'occurrence', name='unique_gps_visit'),
    )

    @property
    def effective_gc_code(self) -> str | None:
        return self.gc_code or self.resolved_gc_code

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'raw_code': self.raw_code,
            'gc_code': self.gc_code,
            'resolved_gc_code': self.resolved_gc_code,
            'resolution_source': self.resolution_source,
            'visited_at': self.visited_at.isoformat() + 'Z' if self.visited_at else None,
            'status_raw': self.status_raw,
            'status': self.status,
            'comment': self.comment,
            'state': self.state,
            'log_reference_code': self.log_reference_code,
            'nm_log_reference_code': self.nm_log_reference_code,
            'utc_offset_minutes': self.utc_offset_minutes,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'position_source': self.position_source,
            'remote_found_on': self.remote_found_on.isoformat() if self.remote_found_on else None,
            'remote_checked_at': self.remote_checked_at.isoformat() + 'Z' if self.remote_checked_at else None,
        }


class GpsZoneOperation(db.Model):
    """
    Un ajout de caches à une zone depuis les visites GPS (« Préparer la sortie »).

    Le journal permet d'annuler : pendant l'ajout (arrêt entre deux caches) comme
    juste après, on retire les seules lignes ``created`` ou ``copied`` par cet ajout,
    et la zone si l'ajout l'a créée. ``zone_id`` n'est pas une clé étrangère : la zone
    peut disparaître à l'annulation.

    États : ``running``, ``done``, ``cancelled``, ``interrupted`` (client parti en
    cours de flux : rien n'est retiré d'office, l'annulation reste possible).
    """
    __tablename__ = 'gps_zone_operation'

    id = db.Column(db.String(64), primary_key=True)
    zone_id = db.Column(db.Integer, nullable=False, index=True)
    zone_created = db.Column(db.Boolean, nullable=False, default=False)
    state = db.Column(db.String(20), nullable=False, default='running')
    # Jours locaux (AAAA-MM-JJ) de la sortie, JSON.
    days = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    finished_at = db.Column(db.DateTime)

    items = db.relationship('GpsZoneOperationItem', backref='operation', cascade='all, delete-orphan',
                            lazy=True, order_by='GpsZoneOperationItem.id')

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'zone_id': self.zone_id,
            'zone_created': bool(self.zone_created),
            'state': self.state,
            'days': json.loads(self.days) if self.days else [],
            'counts': {
                action: sum(1 for item in self.items if item.action == action)
                for action in ('existing', 'copied', 'created')
            },
        }


class GpsZoneOperationItem(db.Model):
    """Une cache traitée par un ajout : ``existing``, ``copied`` ou ``created``."""
    __tablename__ = 'gps_zone_operation_item'

    id = db.Column(db.Integer, primary_key=True)
    operation_id = db.Column(db.String(64), db.ForeignKey('gps_zone_operation.id', ondelete='CASCADE'),
                             nullable=False, index=True)
    gc_code = db.Column(db.String(20), nullable=False)
    geocache_id = db.Column(db.Integer)
    action = db.Column(db.String(10), nullable=False)


class GpsTrackDay(db.Model):
    """
    Tracé d'une journée de visites, lu dans les traces du GPS (``GPX/Current``,
    ``GPX/Archive``) et simplifié : il sert à la carte de la sortie et au résumé du
    jour, et reste disponible une fois le GPS débranché.
    """
    __tablename__ = 'gps_track_day'

    day = db.Column(db.String(10), primary_key=True)
    # [[lat, lon, epoch_s], …], simplifié (Douglas-Peucker ~10 m).
    points = db.Column(db.Text, nullable=False)
    distance_m = db.Column(db.Float)
    started_at = db.Column(db.DateTime)
    ended_at = db.Column(db.DateTime)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    def to_dict(self) -> dict:
        return {
            'day': self.day,
            'points': json.loads(self.points) if self.points else [],
            'distance_m': self.distance_m,
            'started_at': self.started_at.isoformat() + 'Z' if self.started_at else None,
            'ended_at': self.ended_at.isoformat() + 'Z' if self.ended_at else None,
        }


class GpsDeviceCache(db.Model):
    """
    Une cache présente dans les GPX du GPS (Pocket Queries chargées) : nom, type et
    coordonnées avant tout import, et le fichier d'où la créer sans réseau.
    """
    __tablename__ = 'gps_device_cache'

    gc_code = db.Column(db.String(20), primary_key=True)
    name = db.Column(db.String(255))
    cache_type = db.Column(db.String(100))
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    gpx_file = db.Column(db.String(500), nullable=False)
    gpx_mtime = db.Column(db.Float)

    def to_dict(self) -> dict:
        return {
            'gc_code': self.gc_code,
            'name': self.name,
            'cache_type': self.cache_type,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'gpx_date': datetime.fromtimestamp(self.gpx_mtime, tz=timezone.utc).date().isoformat()
            if self.gpx_mtime else None,
        }
