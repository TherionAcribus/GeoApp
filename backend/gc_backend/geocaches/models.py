from __future__ import annotations

import codecs
import json
import re
from datetime import datetime, timezone

from ..database import db
from ..utils.dates import isoformat_utc


class Geocache(db.Model):
    __tablename__ = 'geocache'

    id = db.Column(db.Integer, primary_key=True)
    gc_code = db.Column(db.String(20), nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    url = db.Column(db.String(500))
    type = db.Column(db.String(100))
    size = db.Column(db.String(50))
    owner = db.Column(db.String(255))
    # GUID Geocaching du propriétaire : seule clé acceptée par le centre de
    # messages (`/account/messagecenter?recipientId=`). Renseigné par le scrape,
    # NULL sur les géocaches importées avant son introduction (rattrapage à la
    # demande via `/api/geocaches/<id>/owner-link`).
    owner_guid = db.Column(db.String(36))
    difficulty = db.Column(db.Float)
    terrain = db.Column(db.Float)
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    placed_at = db.Column(db.DateTime)
    status = db.Column(db.String(50), default='active')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    # Dernière écriture sur la ligne, quelle qu'elle soit. Toutes les tables filles en
    # avaient une ; la géocache elle-même, non — et c'est pourtant elle qui porte le
    # listing, les attributs et les coordonnées corrigées. Sans ce marqueur, aucun cache
    # de bundle d'analyse ne pouvait savoir qu'une correction de coordonnées venait
    # d'avoir lieu (voir `services/outing_bundle_cache.py`). Tenue par l'ORM, par lequel
    # passent toutes les écritures de cette table.
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Données enrichies (scraping)
    coordinates_raw = db.Column(db.String(100))  # Coordonnées affichées au format Geocaching (peuvent être corrigées)
    is_corrected = db.Column(db.Boolean)
    original_latitude = db.Column(db.Float)  # Coordonnées originales en décimal (pour la carte)
    original_longitude = db.Column(db.Float)  # Coordonnées originales en décimal (pour la carte)
    original_coordinates_raw = db.Column(db.String(100))  # Coordonnées originales au format Geocaching (format utilisé par les joueurs)
    description_html = db.Column(db.Text)
    description_raw = db.Column(db.Text)
    description_override_html = db.Column(db.Text)
    description_override_raw = db.Column(db.Text)
    description_override_updated_at = db.Column(db.DateTime)
    description_override_source = db.Column(db.String(20))  # 'manual' | 'translation'
    hints = db.Column(db.Text)
    hints_decoded = db.Column(db.Text)
    hints_decoded_override = db.Column(db.Text)
    hints_decoded_override_updated_at = db.Column(db.DateTime)
    hints_decoded_override_source = db.Column(db.String(20))  # 'manual' | 'translation'
    attributes = db.Column(db.JSON)
    favorites_count = db.Column(db.Integer)
    logs_count = db.Column(db.Integer)
    # Nombre de logs que la cache possède sur Geocaching.com, par opposition à
    # `logs_count` que le rafraîchissement écrase avec le nombre de logs stockés
    # en local. C'est lui qui permet de savoir qu'il reste des logs à récupérer.
    # NULL = inconnu (cache jamais scrapée, ou logbook muet sur le total).
    logs_total_available = db.Column(db.Integer)
    # Nombre de trouvailles (« Found it » + « Attended » + « Webcam ») annoncé par
    # les compteurs de la page de la cache. Contrairement à `logs_count`, il ne
    # dépend pas de ce qui a été rafraîchi en local : c'est le dénominateur du
    # pourcentage de favoris. NULL = inconnu (cache jamais re-scrapée).
    finds_count = db.Column(db.Integer)
    # Pourcentage de favoris (0-100), dérivé de `favorites_count / finds_count` et
    # stocké pour pouvoir trier et filtrer en SQL. Toujours écrit via
    # `update_favorites_percent()`, jamais à la main. NULL = non calculable.
    favorites_percent = db.Column(db.Float)
    images = db.Column(db.JSON)  # liste d'objets {url: str}
    found = db.Column(db.Boolean)
    found_date = db.Column(db.DateTime)
    solved = db.Column(db.String(20), default='not_solved')  # not_solved, in_progress, solved

    gc_personal_note = db.Column(db.Text)
    gc_personal_note_synced_at = db.Column(db.DateTime)
    gc_personal_note_last_pushed_at = db.Column(db.DateTime)

    zone_id = db.Column(db.Integer, db.ForeignKey('zone.id'), nullable=False)
    zone = db.relationship('Zone', backref=db.backref('geocaches', lazy=True))

    __table_args__ = (
        db.UniqueConstraint('gc_code', 'zone_id', name='unique_gc_code_zone'),
    )

    waypoints = db.relationship('GeocacheWaypoint', back_populates='geocache', cascade='all, delete-orphan', lazy=True)
    checkers = db.relationship('GeocacheChecker', back_populates='geocache', cascade='all, delete-orphan', lazy=True)
    logs = db.relationship('GeocacheLog', back_populates='geocache', cascade='all, delete-orphan', lazy=True, order_by='desc(GeocacheLog.date)')
    notes = db.relationship('Note', secondary='geocache_note', back_populates='geocaches', lazy=True)
    images_v2 = db.relationship('GeocacheImage', back_populates='geocache', cascade='all, delete-orphan', lazy=True)
    observations = db.relationship('UserObservation', back_populates='geocache', cascade='all, delete-orphan', lazy=True)
    logging_tasks = db.relationship(
        'GeocacheLoggingTask',
        back_populates='geocache',
        cascade='all, delete-orphan',
        lazy=True,
        order_by='GeocacheLoggingTask.position',
    )
    earthcoach_workspace = db.relationship(
        'EarthCoachWorkspace',
        back_populates='geocache',
        cascade='all, delete-orphan',
        uselist=False,
        lazy=True,
    )
    earthcoach_image_contexts = db.relationship(
        'EarthCoachImageContext',
        back_populates='geocache',
        cascade='all, delete-orphan',
        lazy=True,
    )
    earthcoach_image_groups = db.relationship(
        'EarthCoachImageGroup',
        back_populates='geocache',
        cascade='all, delete-orphan',
        lazy=True,
    )
    earthcoach_results = db.relationship(
        'EarthCoachResult',
        back_populates='geocache',
        cascade='all, delete-orphan',
        lazy=True,
    )
    puzzle_states = db.relationship('GeocachePuzzleState', back_populates='geocache', cascade='all, delete-orphan', lazy=True)
    # Une seule analyse de logs par géocache : la relancer remplace la précédente.
    logs_analysis = db.relationship(
        'GeocacheLogsAnalysis',
        back_populates='geocache',
        cascade='all, delete-orphan',
        uselist=False,
        lazy=True,
    )

    def update_favorites_percent(self) -> float | None:
        """
        Recalcule `favorites_percent` depuis `favorites_count` et `finds_count`.

        À appeler après toute écriture de l'un des deux. Le dénominateur est le
        nombre de trouvailles, comme sur Geocaching.com : `logs_count` compte les
        logs stockés en local et donnerait des pourcentages supérieurs à 100 %
        tant que le logbook n'est pas entièrement chargé.

        Retourne la valeur écrite, ``None`` quand elle n'est pas calculable.
        """
        favorites = self.favorites_count
        finds = self.finds_count
        if not isinstance(favorites, int) or not isinstance(finds, int) or finds <= 0:
            self.favorites_percent = None
        else:
            self.favorites_percent = round(favorites * 100.0 / finds, 1)
        return self.favorites_percent

    def to_list_item(self) -> dict:
        return {
            'id': self.id,
            'name': self.name,
            'gc_code': self.gc_code,
        }

    def to_summary(self) -> dict:
        """
        Vue légère d'une géocache : de quoi la lister et l'identifier sans payer le
        `to_dict()` complet, qui embarque description, waypoints, checkers et images.
        """
        return {
            'id': self.id,
            'gc_code': self.gc_code,
            'name': self.name,
            'url': self.url,
            'type': self.type,
            'size': self.size,
            'owner': self.owner,
            'difficulty': self.difficulty,
            'terrain': self.terrain,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'placed_at': self.placed_at.isoformat() if self.placed_at else None,
            'status': self.status,
            'zone_id': self.zone_id,
            'favorites_count': self.favorites_count,
            'logs_count': self.logs_count,
            'logs_total_available': self.logs_total_available,
            'finds_count': self.finds_count,
            'favorites_percent': self.favorites_percent,
            'found': self.found,
            'found_date': self.found_date.isoformat() if self.found_date else None,
            'solved': self.solved,
        }

    @staticmethod
    def decode_hint_rot13(value: str) -> str:
        return codecs.decode(value, 'rot_13')

    def to_dict(self) -> dict:
        decoded_hints = self.hints_decoded
        if decoded_hints is None and self.hints:
            decoded_hints = self.decode_hint_rot13(self.hints)
        return {
            'id': self.id,
            'gc_code': self.gc_code,
            'name': self.name,
            'url': self.url,
            'type': self.type,
            'size': self.size,
            'owner': self.owner,
            'owner_guid': self.owner_guid,
            'difficulty': self.difficulty,
            'terrain': self.terrain,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'placed_at': self.placed_at.isoformat() if self.placed_at else None,
            'status': self.status,
            'zone_id': self.zone_id,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'coordinates_raw': self.coordinates_raw,
            'is_corrected': self.is_corrected,
            'original_latitude': self.original_latitude,
            'original_longitude': self.original_longitude,
            'original_coordinates_raw': self.original_coordinates_raw,
            'description_html': self.description_html,
            'description_raw': self.description_raw,
            'description_override_html': self.description_override_html,
            'description_override_raw': self.description_override_raw,
            'description_override_updated_at': self.description_override_updated_at.isoformat() if self.description_override_updated_at else None,
            'description_override_source': self.description_override_source,
            'hints': self.hints,
            'hints_decoded': decoded_hints,
            'hints_decoded_override': self.hints_decoded_override,
            'hints_decoded_override_updated_at': self.hints_decoded_override_updated_at.isoformat() if self.hints_decoded_override_updated_at else None,
            'hints_decoded_override_source': self.hints_decoded_override_source,
            'attributes': self.attributes,
            'favorites_count': self.favorites_count,
            'logs_count': self.logs_count,
            'logs_total_available': self.logs_total_available,
            'finds_count': self.finds_count,
            'favorites_percent': self.favorites_percent,
            'images': self.images,
            'found': self.found,
            'found_date': self.found_date.isoformat() if self.found_date else None,
            'solved': self.solved,
            'waypoints': [w.to_dict() for w in (self.waypoints or [])],
            'checkers': [c.to_dict() for c in (self.checkers or [])],
            'gc_personal_note': self.gc_personal_note,
            'gc_personal_note_synced_at': isoformat_utc(self.gc_personal_note_synced_at),
            'gc_personal_note_last_pushed_at': isoformat_utc(self.gc_personal_note_last_pushed_at),
        }


class GeocachePuzzleState(db.Model):
    __tablename__ = 'geocache_puzzle_state'

    id = db.Column(db.Integer, primary_key=True)
    geocache_id = db.Column(db.Integer, db.ForeignKey('geocache.id'), nullable=False, index=True)
    puzzle_type = db.Column(db.String(80), nullable=False, default='sudoku_classic')
    state_key = db.Column(db.String(120), nullable=False, default='default')
    title = db.Column(db.String(255))
    state_json = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    geocache = db.relationship('Geocache', back_populates='puzzle_states')

    __table_args__ = (
        db.UniqueConstraint('geocache_id', 'puzzle_type', 'state_key', name='unique_geocache_puzzle_state'),
    )

    def to_dict(self) -> dict:
        try:
            state = json.loads(self.state_json) if self.state_json else {}
        except json.JSONDecodeError:
            state = {}

        return {
            'id': self.id,
            'geocache_id': self.geocache_id,
            'puzzle_type': self.puzzle_type,
            'state_key': self.state_key,
            'title': self.title,
            'state': state,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class GeocacheImage(db.Model):
    __tablename__ = 'geocache_image'

    id = db.Column(db.Integer, primary_key=True)
    geocache_id = db.Column(db.Integer, db.ForeignKey('geocache.id'), nullable=False, index=True)
    source_url = db.Column(db.String(2000), nullable=False)

    stored = db.Column(db.Boolean, default=False)
    stored_path = db.Column(db.String(1000))
    mime_type = db.Column(db.String(100))
    byte_size = db.Column(db.Integer)
    sha256 = db.Column(db.String(64))

    parent_image_id = db.Column(db.Integer, db.ForeignKey('geocache_image.id'))
    derivation_type = db.Column(db.String(20), default='original')
    crop_rect = db.Column(db.JSON)

    editor_state_json = db.Column(db.Text)

    image_type = db.Column(db.String(20), default='listing')

    title = db.Column(db.String(255))
    note = db.Column(db.Text)
    tags = db.Column(db.JSON)
    detected_features = db.Column(db.JSON)
    qr_payload = db.Column(db.Text)
    ocr_text = db.Column(db.Text)
    ocr_language = db.Column(db.String(20))

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    geocache = db.relationship('Geocache', back_populates='images_v2')
    parent_image = db.relationship('GeocacheImage', remote_side=[id])
    earthcoach_context = db.relationship(
        'EarthCoachImageContext',
        back_populates='image',
        cascade='all, delete-orphan',
        uselist=False,
        lazy=True,
    )
    earthcoach_group_members = db.relationship(
        'EarthCoachImageGroupMember',
        back_populates='image',
        cascade='all, delete-orphan',
        lazy=True,
    )

    __table_args__ = (
        db.UniqueConstraint('geocache_id', 'source_url', 'parent_image_id', 'derivation_type', name='unique_geocache_image_variant'),
    )

    def get_display_url(self) -> str:
        if self.stored:
            return f'/api/geocache-images/{self.id}/content'
        if self.parent_image_id or (self.source_url or '').startswith('geoapp-upload://'):
            return ''
        return self.source_url

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'geocache_id': self.geocache_id,
            'url': self.get_display_url(),
            'source_url': self.source_url,
            'stored': bool(self.stored),
            'stored_path': self.stored_path,
            'mime_type': self.mime_type,
            'byte_size': self.byte_size,
            'sha256': self.sha256,
            'parent_image_id': self.parent_image_id,
            'derivation_type': self.derivation_type,
            'crop_rect': self.crop_rect,
            'image_type': self.image_type,
            'title': self.title,
            'note': self.note,
            'tags': self.tags,
            'detected_features': self.detected_features,
            'qr_payload': self.qr_payload,
            'ocr_text': self.ocr_text,
            'ocr_language': self.ocr_language,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class GeocacheWaypoint(db.Model):
    __tablename__ = 'geocache_waypoint'

    id = db.Column(db.Integer, primary_key=True)
    geocache_id = db.Column(db.Integer, db.ForeignKey('geocache.id'), nullable=False, index=True)
    prefix = db.Column(db.String(20))
    lookup = db.Column(db.String(50))
    name = db.Column(db.String(255))
    type = db.Column(db.String(100))
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    gc_coords = db.Column(db.String(100))
    note = db.Column(db.Text)
    note_override = db.Column(db.Text)
    note_override_updated_at = db.Column(db.DateTime)
    note_override_source = db.Column(db.String(20))  # 'manual' | 'translation'

    geocache = db.relationship('Geocache', back_populates='waypoints')

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'prefix': self.prefix,
            'lookup': self.lookup,
            'name': self.name,
            'type': self.type,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'gc_coords': self.gc_coords,
            'note': self.note,
            'note_override': self.note_override,
            'note_override_updated_at': self.note_override_updated_at.isoformat() if self.note_override_updated_at else None,
            'note_override_source': self.note_override_source,
        }


class UserObservationImage(db.Model):
    __tablename__ = 'user_observation_image'

    observation_id = db.Column(db.Integer, db.ForeignKey('user_observation.id'), primary_key=True)
    image_id = db.Column(db.Integer, db.ForeignKey('geocache_image.id'), primary_key=True)
    linked_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class UserObservation(db.Model):
    __tablename__ = 'user_observation'

    id = db.Column(db.Integer, primary_key=True)
    geocache_id = db.Column(db.Integer, db.ForeignKey('geocache.id'), nullable=False, index=True)
    user_id = db.Column(db.String(100), default='local-user')
    observation_type = db.Column(db.String(20), nullable=False, default='observation')
    content = db.Column(db.Text, nullable=False)
    observed_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    waypoint_id = db.Column(db.Integer, db.ForeignKey('geocache_waypoint.id'), nullable=True, index=True)
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    coordinates_raw = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    geocache = db.relationship('Geocache', back_populates='observations')
    waypoint = db.relationship('GeocacheWaypoint')
    images = db.relationship('GeocacheImage', secondary='user_observation_image', lazy=True)

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'geocache_id': self.geocache_id,
            'cache_id': str(self.geocache_id),
            'user_id': self.user_id,
            'observation_type': self.observation_type,
            'content': self.content,
            'note': self.content,
            'observed_at': self.observed_at.isoformat() if self.observed_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
            'waypoint_id': self.waypoint_id,
            'coordinates_raw': self.coordinates_raw,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'images': [image.to_dict() for image in (self.images or [])],
        }


class GeocacheLoggingTask(db.Model):
    """Tache de log d'une EarthCache: une question demandee par le proprietaire.

    Permet de suivre chaque question du CO, ce qu'il faut observer pour y repondre,
    le brouillon de reponse et l'observation terrain qui la justifie. Sert de base
    au mode resolver structure d'EarthCoach (Question -> Reponse -> Observation ->
    Confiance -> A completer).
    """
    __tablename__ = 'geocache_logging_task'

    STATUSES = ('todo', 'field', 'answered')
    # `photo` : consigne photo a joindre au log (« photo de vous avec le
    # panneau »). Ce n'est pas une question : elle n'appelle aucune reponse.
    KINDS = ('question', 'photo')

    id = db.Column(db.Integer, primary_key=True)
    geocache_id = db.Column(db.Integer, db.ForeignKey('geocache.id'), nullable=False, index=True)
    position = db.Column(db.Integer, nullable=False, default=0)
    question = db.Column(db.Text, nullable=False)
    guidance = db.Column(db.Text)
    answer = db.Column(db.Text)
    status = db.Column(db.String(20), nullable=False, default='todo')
    requires_photo = db.Column(db.Boolean, nullable=False, default=False)
    kind = db.Column(db.String(16), nullable=False, default='question', server_default='question')
    observation_id = db.Column(
        db.Integer,
        db.ForeignKey('user_observation.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )
    source = db.Column(db.String(20), nullable=False, default='manual')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    geocache = db.relationship('Geocache', back_populates='logging_tasks')
    observation = db.relationship('UserObservation')

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'geocache_id': self.geocache_id,
            'position': self.position,
            'question': self.question,
            'guidance': self.guidance,
            'answer': self.answer,
            'status': self.status,
            'requires_photo': bool(self.requires_photo),
            'kind': self.kind or 'question',
            'observation_id': self.observation_id,
            'source': self.source,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class EarthCoachWorkspace(db.Model):
    __tablename__ = 'earthcoach_workspace'

    geocache_id = db.Column(
        db.Integer,
        db.ForeignKey('geocache.id', ondelete='CASCADE'),
        primary_key=True,
    )
    general_comment = db.Column(db.Text)
    selected_language = db.Column(db.String(20))
    description_fingerprint = db.Column(db.String(64))
    version = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    geocache = db.relationship('Geocache', back_populates='earthcoach_workspace')


class EarthCoachImageContext(db.Model):
    __tablename__ = 'earthcoach_image_context'

    id = db.Column(db.Integer, primary_key=True)
    geocache_id = db.Column(
        db.Integer,
        db.ForeignKey('geocache.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    image_id = db.Column(
        db.Integer,
        db.ForeignKey('geocache_image.id', ondelete='CASCADE'),
        nullable=False,
        unique=True,
        index=True,
    )
    included = db.Column(db.Boolean, nullable=False, default=False)
    comment = db.Column(db.Text)
    waypoint_id = db.Column(
        db.Integer,
        db.ForeignKey('geocache_waypoint.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )
    observation_id = db.Column(
        db.Integer,
        db.ForeignKey('user_observation.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )
    position = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    geocache = db.relationship('Geocache', back_populates='earthcoach_image_contexts')
    image = db.relationship('GeocacheImage', back_populates='earthcoach_context')
    waypoint = db.relationship('GeocacheWaypoint')
    observation = db.relationship('UserObservation')


class EarthCoachImageGroup(db.Model):
    __tablename__ = 'earthcoach_image_group'

    id = db.Column(db.Integer, primary_key=True)
    geocache_id = db.Column(
        db.Integer,
        db.ForeignKey('geocache.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(255), nullable=False)
    instruction = db.Column(db.Text)
    waypoint_id = db.Column(
        db.Integer,
        db.ForeignKey('geocache_waypoint.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )
    position = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    geocache = db.relationship('Geocache', back_populates='earthcoach_image_groups')
    waypoint = db.relationship('GeocacheWaypoint')
    members = db.relationship(
        'EarthCoachImageGroupMember',
        back_populates='group',
        cascade='all, delete-orphan',
        lazy=True,
        order_by='EarthCoachImageGroupMember.position',
    )


class EarthCoachImageGroupMember(db.Model):
    __tablename__ = 'earthcoach_image_group_member'

    group_id = db.Column(
        db.Integer,
        db.ForeignKey('earthcoach_image_group.id', ondelete='CASCADE'),
        primary_key=True,
    )
    image_id = db.Column(
        db.Integer,
        db.ForeignKey('geocache_image.id', ondelete='CASCADE'),
        primary_key=True,
    )
    role = db.Column(db.String(20), nullable=False, default='other')
    position = db.Column(db.Integer, nullable=False, default=0)

    group = db.relationship('EarthCoachImageGroup', back_populates='members')
    image = db.relationship('GeocacheImage', back_populates='earthcoach_group_members')


class EarthCoachResult(db.Model):
    __tablename__ = 'earthcoach_result'

    id = db.Column(db.Integer, primary_key=True)
    geocache_id = db.Column(
        db.Integer,
        db.ForeignKey('geocache.id', ondelete='CASCADE'),
        nullable=False,
        index=True,
    )
    request_id = db.Column(db.String(64), nullable=False, unique=True, index=True)
    action = db.Column(db.String(20), nullable=False)
    session_id = db.Column(db.String(255))
    context_snapshot = db.Column(db.JSON, nullable=False)
    # `proposals` = version produite par le modele. Les corrections relues par
    # l'utilisateur vivent dans `edited_proposals` : une recapture IA du meme
    # request_id ne peut pas les ecraser.
    proposals = db.Column(db.JSON, nullable=False)
    edited_proposals = db.Column(db.JSON, nullable=True)
    markdown = db.Column(db.Text)
    # Reponse finale generee depuis les propositions relues : rattachee au
    # resultat source pour rester visible et copiable dans le dossier.
    final_answer = db.Column(db.Text)
    # Traduction du message final dans la langue de l'utilisateur, pour le
    # relire avant envoi quand le message part dans une autre langue.
    final_answer_control = db.Column(db.Text)
    # Message tel que le modele l'a genere : `final_answer` peut ensuite etre
    # retouche a la main, la version de controle ne traduit que celui-ci.
    final_answer_generated = db.Column(db.Text)
    # Log public prepare depuis ce resultat : jamais les reponses, qui partent
    # au proprietaire par message.
    log_draft = db.Column(db.Text)
    # Resultat qui fait foi pour cette geocache (un seul a la fois) : il passe
    # en tete du dossier et ses corrections sont proposees aux suivants.
    is_reference = db.Column(db.Boolean, nullable=False, default=False, server_default='0')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    geocache = db.relationship('Geocache', back_populates='earthcoach_results')

    def snapshot_tasks(self) -> list[dict]:
        """Questions telles qu'elles etaient a la generation, en version legere :
        de quoi numeroter les propositions sans renvoyer tout l'instantane."""
        snapshot = self.context_snapshot if isinstance(self.context_snapshot, dict) else {}
        tasks = snapshot.get('loggingTasks') or snapshot.get('logging_tasks') or []
        if not isinstance(tasks, list):
            return []
        summary = []
        for item in tasks:
            if not isinstance(item, dict):
                continue
            match = re.search(r'(\d+)$', str(item.get('id') or ''))
            if not match:
                continue
            summary.append({
                'id': int(match.group(1)),
                'position': item.get('position'),
                'question': item.get('question'),
                'kind': item.get('kind') or 'question',
            })
        return summary

    def to_dict(self, include_snapshot: bool = True) -> dict:
        data = {
            'id': self.id,
            'geocache_id': self.geocache_id,
            'request_id': self.request_id,
            'action': self.action,
            'session_id': self.session_id,
            'snapshot_tasks': self.snapshot_tasks(),
            # `proposals` expose la version effective (corrigee si elle existe),
            # `ai_proposals` la version brute du modele pour comparaison/reset.
            'proposals': self.edited_proposals if self.edited_proposals is not None else self.proposals,
            'ai_proposals': self.proposals,
            'proposals_edited': self.edited_proposals is not None,
            'markdown': self.markdown,
            'final_answer': self.final_answer,
            'final_answer_control': self.final_answer_control,
            'final_answer_generated': self.final_answer_generated,
            'log_draft': self.log_draft,
            'is_reference': bool(self.is_reference),
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_snapshot:
            # Listing HTML complet, observations, questions : lourd, et inutile
            # pour afficher la liste des resultats du dossier.
            data['context_snapshot'] = self.context_snapshot
        return data


class GeocacheChecker(db.Model):
    __tablename__ = 'geocache_checker'

    id = db.Column(db.Integer, primary_key=True)
    geocache_id = db.Column(db.Integer, db.ForeignKey('geocache.id'), nullable=False, index=True)
    name = db.Column(db.String(100))
    url = db.Column(db.String(1000))

    geocache = db.relationship('Geocache', back_populates='checkers')

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'name': self.name,
            'url': self.url,
        }


#: Types de log normalisés qui comptent comme une trouvaille, miroir de
#: `scraper.FIND_LOGTYPE_IDS` côté base. Sert à recalculer `finds_count` quand
#: le logbook est intégralement stocké en local.
FIND_LOG_TYPES = ('Found', 'Attended', 'Webcam')


class GeocacheLog(db.Model):
    """
    Modèle représentant un log (commentaire) laissé sur une géocache.
    Les logs sont récupérés depuis Geocaching.com et stockés localement.
    """
    __tablename__ = 'geocache_log'

    id = db.Column(db.Integer, primary_key=True)
    geocache_id = db.Column(db.Integer, db.ForeignKey('geocache.id'), nullable=False, index=True)
    
    # ID externe du log sur Geocaching.com (pour éviter les doublons)
    external_id = db.Column(db.String(50), index=True)
    
    # Auteur du log
    author = db.Column(db.String(255))
    author_guid = db.Column(db.String(100))  # GUID de l'auteur sur Geocaching.com
    
    # Contenu du log
    text = db.Column(db.Text)
    date = db.Column(db.DateTime, index=True)
    
    # Type de log normalisé : Found, Did Not Find, Note, Owner Maintenance, etc.
    log_type = db.Column(db.String(50), index=True)
    
    # Log marqué comme favori par l'auteur
    is_favorite = db.Column(db.Boolean, default=False)

    # Log écrit par un de mes amis Geocaching.com. Renseigné au rafraîchissement
    # via le paramètre `sf=true` du logbook : c'est geocaching.com qui filtre
    # selon ma liste d'amis (même mécanisme que c:geo).
    is_friend_log = db.Column(db.Boolean, default=False, index=True)

    # Log écrit avec mon propre compte Geocaching.com. Renseigné au
    # rafraîchissement via `sp=true`, pendant de `sf=true` pour les amis ; posé
    # directement à la soumission d'un log, qui n'a pas besoin du logbook pour
    # savoir qu'il est à moi.
    is_own_log = db.Column(db.Boolean, default=False)

    # Métadonnées
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    geocache = db.relationship('Geocache', back_populates='logs')

    # `selectin` et pas le `lazy=True` par défaut : une page de logs en charge
    # 25 à 50 d'un coup, et un chargement paresseux par log ferait autant de
    # requêtes que de logs pour un panneau qui n'en fait qu'une aujourd'hui.
    images = db.relationship(
        'GeocacheLogImage',
        back_populates='log',
        cascade='all, delete-orphan',
        lazy='selectin',
        order_by='GeocacheLogImage.id',
    )

    __table_args__ = (
        db.UniqueConstraint('geocache_id', 'external_id', name='unique_log_per_geocache'),
    )

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'external_id': self.external_id,
            'author': self.author,
            'author_guid': self.author_guid,
            'text': self.text,
            'date': self.date.isoformat() if self.date else None,
            'log_type': self.log_type,
            'is_favorite': self.is_favorite,
            'is_friend_log': bool(self.is_friend_log),
            'is_own_log': bool(self.is_own_log),
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'images': [image.to_dict() for image in self.images],
        }

    @staticmethod
    def normalize_log_type(log_type: str | None) -> str:
        """
        Normalise le type de log pour avoir une cohérence dans la base de données.
        
        Args:
            log_type: Type de log brut depuis l'API Geocaching
            
        Returns:
            Type de log normalisé
        """
        if not log_type:
            return 'Other'
        
        log_type_lower = log_type.lower().strip()
        
        # Mapping des types de logs courants
        type_mapping = {
            'found it': 'Found',
            'found': 'Found',
            "didn't find it": 'Did Not Find',
            'did not find': 'Did Not Find',
            'dnf': 'Did Not Find',
            'write note': 'Note',
            'note': 'Note',
            'webcam photo taken': 'Webcam',
            'webcam': 'Webcam',
            'owner maintenance': 'Owner Maintenance',
            'maintenance': 'Owner Maintenance',
            'needs maintenance': 'Needs Maintenance',
            'needs archived': 'Needs Archived',
            'will attend': 'Will Attend',
            'attended': 'Attended',
            'temporarily disable listing': 'Temporarily Disabled',
            'enable listing': 'Enabled',
            'publish listing': 'Published',
            'retract listing': 'Retracted',
            'archive': 'Archived',
            'unarchive': 'Unarchived',
            'reviewer note': 'Reviewer Note',
            'post reviewer note': 'Reviewer Note',
        }
        
        if log_type_lower in type_mapping:
            return type_mapping[log_type_lower]
        
        # Par défaut, capitaliser la première lettre
        return log_type.strip().title()


class GeocacheLogImage(db.Model):
    """
    Photo jointe à un log, telle que le logbook l'annonce.

    Table séparée de `geocache_image` à dessein : les photos de logs sont
    nombreuses (un quart des logs en porte) et parlent d'une visite, pas de la
    cache. Les verser dans `geocache_image` noierait la galerie, l'éditeur
    d'image et l'OCR sous des centaines de vignettes de conteneurs.

    Deux états bien distincts :

    - **connue** : le rafraîchissement a lu les métadonnées du logbook. C'est
      gratuit, et c'est tout ce que fait `/logs/refresh`.
    - **stockée** (`stored`) : les octets sont sur disque, donc consultables
      hors ligne — l'usage terrain de l'application. Le téléchargement est un
      acte séparé, que la préférence `geoApp.logs.downloadImages` pilote.
    """
    __tablename__ = 'geocache_log_image'

    id = db.Column(db.Integer, primary_key=True)
    geocache_log_id = db.Column(
        db.Integer, db.ForeignKey('geocache_log.id'), nullable=False, index=True
    )
    # Dupliqué depuis le log : c'est lui qui groupe les fichiers sur disque, et
    # il doit rester lisible pour purger un dossier sans recharger les logs.
    geocache_id = db.Column(db.Integer, db.ForeignKey('geocache.id'), nullable=False, index=True)

    # `ImageID` du logbook, ce qui rend le rafraîchissement idempotent.
    external_id = db.Column(db.String(100), index=True)

    source_url = db.Column(db.String(2000), nullable=False)
    title = db.Column(db.String(255))
    description = db.Column(db.Text)
    # Date de prise de vue annoncée par le logbook (`Created` de l'image).
    taken_at = db.Column(db.DateTime)

    stored = db.Column(db.Boolean, default=False)
    stored_path = db.Column(db.String(1000))
    mime_type = db.Column(db.String(100))
    byte_size = db.Column(db.Integer)
    sha256 = db.Column(db.String(64))

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    log = db.relationship('GeocacheLog', back_populates='images')

    __table_args__ = (
        db.UniqueConstraint('geocache_log_id', 'external_id', name='unique_image_per_log'),
    )

    def get_display_url(self) -> str | None:
        """
        URL que le front peut mettre dans un `<img src>`, ou `None`.

        Volontairement `None` tant que l'image n'est pas stockée, **même si**
        `source_url` est connue et publique : c'est ce qui garantit qu'une
        préférence de téléchargement désactivée coupe réellement le trafic vers
        geocaching.com, au lieu de ne couper que l'écriture disque.
        """
        return f'/api/geocache-log-images/{self.id}/content' if self.stored else None

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'geocache_log_id': self.geocache_log_id,
            'external_id': self.external_id,
            # `display_url` sert à l'affichage, `source_url` seulement à
            # « ouvrir sur Geocaching.com » : ne jamais afficher la seconde.
            'display_url': self.get_display_url(),
            'source_url': self.source_url,
            'title': self.title,
            'description': self.description,
            'taken_at': self.taken_at.isoformat() if self.taken_at else None,
            'stored': bool(self.stored),
            'mime_type': self.mime_type,
            'byte_size': self.byte_size,
        }


class GeocacheLogsAnalysis(db.Model):
    """
    Analyse IA des logs d'une géocache, telle que l'utilisateur l'a demandée.

    Une analyse coûte un appel de modèle et quelques milliers de tokens : la
    perdre au moindre changement de géocache, c'est la repayer. Elle est donc
    stockée, à raison d'**une par géocache** — relancer remplace la précédente,
    puisque c'est bien la même question posée sur des logs plus frais.

    Les compteurs enregistrés avec le texte disent sur quoi l'analyse a porté :
    combien de logs lui ont été soumis (`analyzed_count`), combien la base en
    comptait alors (`stored_count`) et combien la cache en affichait sur
    Geocaching.com (`total_available`). C'est ce qui permet à l'interface
    d'annoncer honnêtement son périmètre, et de signaler qu'elle a vieilli quand
    des logs sont arrivés depuis.
    """

    __tablename__ = 'geocache_logs_analysis'

    id = db.Column(db.Integer, primary_key=True)
    geocache_id = db.Column(
        db.Integer, db.ForeignKey('geocache.id'), nullable=False, index=True, unique=True
    )

    # Réponse du modèle, en Markdown.
    content = db.Column(db.Text, nullable=False)

    # Modèle qui a répondu, tel que le frontend le connaît (pour pouvoir dire
    # « analysé par X » et relativiser une analyse produite par un petit modèle).
    model_id = db.Column(db.String(200))

    # Périmètre de l'analyse (voir la docstring).
    analyzed_count = db.Column(db.Integer)
    stored_count = db.Column(db.Integer)
    total_available = db.Column(db.Integer)

    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    geocache = db.relationship('Geocache', back_populates='logs_analysis')

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'geocache_id': self.geocache_id,
            'content': self.content,
            'model_id': self.model_id,
            'analyzed_count': self.analyzed_count,
            'stored_count': self.stored_count,
            'total_available': self.total_available,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }


class Note(db.Model):
    __tablename__ = 'note'

    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    note_type = db.Column(db.String(50), nullable=False)
    source = db.Column(db.String(50), nullable=False, default='user')
    source_plugin = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    geocaches = db.relationship('Geocache', secondary='geocache_note', back_populates='notes')

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'content': self.content,
            'note_type': self.note_type,
            'source': self.source,
            'source_plugin': self.source_plugin,
            'created_at': isoformat_utc(self.created_at),
            'updated_at': isoformat_utc(self.updated_at),
        }


class GeocacheNote(db.Model):
    __tablename__ = 'geocache_note'

    geocache_id = db.Column(db.Integer, db.ForeignKey('geocache.id'), primary_key=True)
    note_id = db.Column(db.Integer, db.ForeignKey('note.id'), primary_key=True, index=True)
    added_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    # Épinglage : propriété de la liaison (cache, note), pas de la note —
    # une note liée à plusieurs caches est épinglée indépendamment sur chacune.
    # NULL = non épinglée ; sinon date d'épinglage (sert aussi d'ordre).
    pinned_at = db.Column(db.DateTime)


class NoteRevision(db.Model):
    """
    Snapshot d'une note du carnet avant modification de contenu ou suppression.

    Filet de sécurité : ni note_id ni geocache_id ne sont des clés étrangères —
    la révision doit survivre à la suppression de la note, voire de la géocache.
    """
    __tablename__ = 'note_revision'

    id = db.Column(db.Integer, primary_key=True)
    note_id = db.Column(db.Integer, index=True)  # valeur brute : la note peut ne plus exister
    geocache_id = db.Column(db.Integer, index=True)  # cache liée au moment du snapshot (recréation)
    kind = db.Column(db.String(20), nullable=False)  # 'edit' ou 'delete'
    content = db.Column(db.Text, nullable=False)
    note_type = db.Column(db.String(50), nullable=False)
    source = db.Column(db.String(50), nullable=False)
    source_plugin = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)

    def to_dict(self, note_exists: bool = False) -> dict:
        return {
            'id': self.id,
            'kind': 'note_edit' if self.kind == 'edit' else 'note_delete',
            'note_id': self.note_id,
            'note_exists': note_exists,
            'content': self.content,
            'note_type': self.note_type,
            'source': self.source,
            'created_at': isoformat_utc(self.created_at),
        }


class GeocachePersonalNoteRevision(db.Model):
    """
    Version de la note personnelle Geocaching.com archivée avant d'être écrasée
    par un envoi. GC.com ne conserve aucun historique : c'est le seul filet.
    """
    __tablename__ = 'geocache_personal_note_revision'

    id = db.Column(db.Integer, primary_key=True)
    geocache_id = db.Column(db.Integer, db.ForeignKey('geocache.id'), index=True)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'kind': 'gc_note',
            'content': self.content,
            'created_at': isoformat_utc(self.created_at),
        }


class PendingCoordinatePush(db.Model):
    """
    Envoi de coordonnées corrigées vers Geocaching.com en attente de retry.

    Créé quand l'envoi automatique (préférence autoPushCorrectedCoordinates)
    échoue — réseau, session expirée. Conservé jusqu'à ce qu'un retry réussisse
    (au prochain lancement ou à la prochaine ouverture de la cache). Une seule
    ligne par géocache : une nouvelle correction met à jour les coordonnées à
    envoyer plutôt que d'empiler des demandes.
    """
    __tablename__ = 'pending_coordinate_push'

    id = db.Column(db.Integer, primary_key=True)
    geocache_id = db.Column(db.Integer, db.ForeignKey('geocache.id'), unique=True, nullable=False, index=True)
    gc_code = db.Column(db.String(20), nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    coordinates_raw = db.Column(db.Text)
    last_error = db.Column(db.Text)
    attempts = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    last_attempt_at = db.Column(db.DateTime)

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'geocache_id': self.geocache_id,
            'gc_code': self.gc_code,
            'coordinates_raw': self.coordinates_raw,
            'last_error': self.last_error,
            'attempts': self.attempts,
            'created_at': isoformat_utc(self.created_at),
            'last_attempt_at': isoformat_utc(self.last_attempt_at),
        }


class SolvedGeocacheArchive(db.Model):
    """
    Table d'archive des données de résolution des géocaches.
    Persiste indépendamment de la table geocache (pas de FK).
    Survit à la suppression de la géocache.
    """
    __tablename__ = 'solved_geocache_archive'

    id = db.Column(db.Integer, primary_key=True)
    gc_code = db.Column(db.String(20), nullable=False, unique=True, index=True)

    # Informations de base (contexte)
    name = db.Column(db.String(255))
    cache_type = db.Column(db.String(100))
    difficulty = db.Column(db.Float)
    terrain = db.Column(db.Float)

    # Résolution
    solved_status = db.Column(db.String(20), default='not_solved')  # not_solved, in_progress, solved
    solved_coordinates_raw = db.Column(db.String(100))
    solved_latitude = db.Column(db.Float)
    solved_longitude = db.Column(db.Float)
    original_coordinates_raw = db.Column(db.String(100))

    # Données de travail (snapshots)
    notes_snapshot = db.Column(db.Text)         # JSON list of {content, note_type, source, source_plugin}
    personal_note = db.Column(db.Text)
    formula_data = db.Column(db.Text)           # JSON {variables: {A:1,...}, formula: '...', result: '...'}
    waypoints_snapshot = db.Column(db.Text)     # JSON list of waypoints

    # Trouvée physiquement
    found = db.Column(db.Boolean)
    found_date = db.Column(db.DateTime)

    # Traçabilité de la résolution
    resolution_method = db.Column(db.String(50))   # manual, formula, plugin, brute_force
    resolution_plugins = db.Column(db.Text)         # JSON list of plugin names
    resolution_diagnostics = db.Column(db.Text)     # JSON snapshot from assistant/plugin executor workflows

    # Métadonnées
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict:
        import json as _json
        def _load(val):
            if val is None:
                return None
            try:
                return _json.loads(val)
            except Exception:
                return val

        return {
            'id': self.id,
            'gc_code': self.gc_code,
            'name': self.name,
            'cache_type': self.cache_type,
            'difficulty': self.difficulty,
            'terrain': self.terrain,
            'solved_status': self.solved_status,
            'solved_coordinates_raw': self.solved_coordinates_raw,
            'solved_latitude': self.solved_latitude,
            'solved_longitude': self.solved_longitude,
            'original_coordinates_raw': self.original_coordinates_raw,
            'notes_snapshot': _load(self.notes_snapshot),
            'personal_note': self.personal_note,
            'formula_data': _load(self.formula_data),
            'waypoints_snapshot': _load(self.waypoints_snapshot),
            'found': self.found,
            'found_date': self.found_date.isoformat() if self.found_date else None,
            'resolution_method': self.resolution_method,
            'resolution_plugins': _load(self.resolution_plugins),
            'resolution_diagnostics': _load(self.resolution_diagnostics),
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }
