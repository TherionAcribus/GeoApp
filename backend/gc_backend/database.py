import logging
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text

logger = logging.getLogger(__name__)

db = SQLAlchemy()

GEOCACHE_IMAGES_V2_BACKFILL_VERSION = '1'
GEOCACHE_IMAGES_V2_BACKFILL_KEY = 'system.geocache_images_v2_backfill_version'


def init_db(app):
    db.init_app(app)

    with app.app_context():
        from .models import Zone, ZoneFolderMember, AppConfig, FriendActivity, FriendFind, GeocacheTrackable, GpsDeviceCache, GpsTrackDay, GpsVisit, GpsZoneOperation, GpsZoneOperationItem, OutingPlan, Trackable  # noqa
        from .geocaches.models import (  # noqa: F401
            EarthCoachImageContext,
            EarthCoachImageGroup,
            EarthCoachImageGroupMember,
            EarthCoachResult,
            EarthCoachWorkspace,
            Geocache,
            GeocacheImage,
            GeocacheLog,
            GeocacheLogsAnalysis,
            GeocacheNote,
            GeocachePuzzleState,
            GeocacheWaypoint,
            Note,
            SolvedGeocacheArchive,
            UserObservation,
            UserObservationImage,
        )
        from .plugins.models import Plugin  # noqa: F401

        logger.info('Creating database tables if not exist...')
        db.create_all()

        run_geocache_images_v2_backfill_once(AppConfig)

        try:
            # Visites GPS : fuseau, secondes et position (geocache_logs.xml, traces du GPS),
            # date de trouvaille lue sur Geocaching.com.
            existing_cols = {row[1] for row in db.session.execute(text("PRAGMA table_info('gps_visit')"))}
            for col, col_type in {
                'utc_offset_minutes': 'INTEGER',
                'seconds': 'INTEGER',
                'latitude': 'REAL',
                'longitude': 'REAL',
                'position_source': 'VARCHAR(20)',
                'remote_found_on': 'DATE',
                'remote_checked_at': 'DATETIME',
            }.items():
                if existing_cols and col not in existing_cols:
                    logger.info('Adding missing column gps_visit.%s (%s)', col, col_type)
                    db.session.execute(text(f'ALTER TABLE gps_visit ADD COLUMN {col} {col_type}'))
            db.session.commit()
        except Exception as error:
            logger.error('SQLite migration error (gps_visit): %s', error)
            db.session.rollback()

        try:
            logger.info('Running lightweight SQLite migrations for geocache columns...')
            existing_cols = set()
            res = db.session.execute(text("PRAGMA table_info('geocache')"))
            for row in res:
                existing_cols.add(row[1])

            to_add: dict[str, str] = {
                'owner_guid': 'VARCHAR(36)',
                'coordinates_raw': 'TEXT',
                'is_corrected': 'BOOLEAN',
                'original_latitude': 'REAL',
                'original_longitude': 'REAL',
                'original_coordinates_raw': 'TEXT',
                'description_html': 'TEXT',
                'description_raw': 'TEXT',
                'description_override_html': 'TEXT',
                'description_override_raw': 'TEXT',
                'description_override_updated_at': 'DATETIME',
                'description_override_source': 'VARCHAR(20)',
                'hints': 'TEXT',
                'hints_decoded': 'TEXT',
                'hints_decoded_override': 'TEXT',
                'hints_decoded_override_updated_at': 'DATETIME',
                'hints_decoded_override_source': 'VARCHAR(20)',
                'attributes': 'JSON',
                'favorites_count': 'INTEGER',
                'logs_count': 'INTEGER',
                'logs_total_available': 'INTEGER',
                # NULL sur les lignes existantes : le pourcentage de favoris reste
                # inconnu jusqu'au prochain scrape, plutôt que faux.
                'finds_count': 'INTEGER',
                'favorites_percent': 'REAL',
                'images': 'JSON',
                'found': 'BOOLEAN',
                'found_date': 'DATETIME',
                'solved': 'VARCHAR(20)',
                'gc_personal_note': 'TEXT',
                'gc_personal_note_synced_at': 'DATETIME',
                'gc_personal_note_last_pushed_at': 'DATETIME',
                # NULL sur les lignes existantes : la première écriture la renseignera.
                # Le cache de bundle ne s'y fie jamais seul, il compte aussi les lignes.
                'updated_at': 'DATETIME',
            }

            for col, col_type in to_add.items():
                if col not in existing_cols:
                    logger.info('Adding missing column geocache.%s (%s)', col, col_type)
                    db.session.execute(text(f'ALTER TABLE geocache ADD COLUMN {col} {col_type}'))
            db.session.commit()
        except Exception as error:
            logger.error('SQLite migration error: %s', error)
            db.session.rollback()

        try:
            logger.info('Running lightweight SQLite migrations for geocache_waypoint columns...')
            existing_cols = set()
            res = db.session.execute(text("PRAGMA table_info('geocache_waypoint')"))
            for row in res:
                existing_cols.add(row[1])

            to_add: dict[str, str] = {
                'note_override': 'TEXT',
                'note_override_updated_at': 'DATETIME',
                'note_override_source': 'VARCHAR(20)',
            }

            for col, col_type in to_add.items():
                if col not in existing_cols:
                    logger.info('Adding missing column geocache_waypoint.%s (%s)', col, col_type)
                    db.session.execute(text(f'ALTER TABLE geocache_waypoint ADD COLUMN {col} {col_type}'))
            db.session.commit()
        except Exception as error:
            logger.error('SQLite migration error (geocache_waypoint): %s', error)
            db.session.rollback()

        try:
            logger.info('Running lightweight SQLite migrations for geocache_image columns...')
            existing_cols = set()
            res = db.session.execute(text("PRAGMA table_info('geocache_image')"))
            for row in res:
                existing_cols.add(row[1])

            to_add: dict[str, str] = {
                'editor_state_json': 'TEXT',
                'image_type': 'VARCHAR(20)',
            }

            for col, col_type in to_add.items():
                if col not in existing_cols:
                    logger.info('Adding missing column geocache_image.%s (%s)', col, col_type)
                    db.session.execute(text(f'ALTER TABLE geocache_image ADD COLUMN {col} {col_type}'))
            db.session.commit()
        except Exception as error:
            logger.error('SQLite migration error (geocache_image): %s', error)
            db.session.rollback()

        try:
            logger.info('Running lightweight SQLite migrations for solved_geocache_archive columns...')
            existing_cols = set()
            res = db.session.execute(text("PRAGMA table_info('solved_geocache_archive')"))
            for row in res:
                existing_cols.add(row[1])

            to_add: dict[str, str] = {
                'resolution_diagnostics': 'TEXT',
            }

            for col, col_type in to_add.items():
                if col not in existing_cols:
                    logger.info('Adding missing column solved_geocache_archive.%s (%s)', col, col_type)
                    db.session.execute(text(f'ALTER TABLE solved_geocache_archive ADD COLUMN {col} {col_type}'))
            db.session.commit()
        except Exception as error:
            logger.error('SQLite migration error (solved_geocache_archive): %s', error)
            db.session.rollback()

        try:
            logger.info('Running lightweight SQLite migrations for geocache_log columns...')
            existing_cols = set()
            res = db.session.execute(text("PRAGMA table_info('geocache_log')"))
            for row in res:
                existing_cols.add(row[1])

            to_add: dict[str, str] = {
                'is_friend_log': 'BOOLEAN',
                'is_own_log': 'BOOLEAN',
            }

            for col, col_type in to_add.items():
                if col not in existing_cols:
                    logger.info('Adding missing column geocache_log.%s (%s)', col, col_type)
                    db.session.execute(text(f'ALTER TABLE geocache_log ADD COLUMN {col} {col_type}'))
            db.session.commit()
        except Exception as error:
            logger.error('SQLite migration error (geocache_log): %s', error)
            db.session.rollback()

        try:
            logger.info('Running lightweight SQLite migrations for friend_activity columns...')
            existing_cols = set()
            res = db.session.execute(text("PRAGMA table_info('friend_activity')"))
            for row in res:
                existing_cols.add(row[1])

            # Ne rien faire si la table n'existe pas encore : create_all() vient
            # de la créer avec le schéma complet.
            if existing_cols:
                to_add: dict[str, str] = {
                    'is_self': 'BOOLEAN',
                }

                for col, col_type in to_add.items():
                    if col not in existing_cols:
                        logger.info('Adding missing column friend_activity.%s (%s)', col, col_type)
                        db.session.execute(text(f'ALTER TABLE friend_activity ADD COLUMN {col} {col_type}'))
                db.session.commit()
        except Exception as error:
            logger.error('SQLite migration error (friend_activity): %s', error)
            db.session.rollback()

        try:
            logger.info('Running lightweight SQLite migrations for friend_find columns...')
            existing_cols = set()
            res = db.session.execute(text("PRAGMA table_info('friend_find')"))
            for row in res:
                existing_cols.add(row[1])

            if existing_cols:
                to_add: dict[str, str] = {
                    'latitude': 'FLOAT',
                    'longitude': 'FLOAT',
                    'cache_name': 'VARCHAR(255)',
                    'cache_type': 'VARCHAR(100)',
                }

                for col, col_type in to_add.items():
                    if col not in existing_cols:
                        logger.info('Adding missing column friend_find.%s (%s)', col, col_type)
                        db.session.execute(text(f'ALTER TABLE friend_find ADD COLUMN {col} {col_type}'))
                db.session.commit()
        except Exception as error:
            logger.error('SQLite migration error (friend_find): %s', error)
            db.session.rollback()

        try:
            logger.info('Running lightweight SQLite migrations for zone columns...')
            existing_cols = set()
            res = db.session.execute(text("PRAGMA table_info('zone')"))
            for row in res:
                existing_cols.add(row[1])

            if existing_cols and 'is_hidden' not in existing_cols:
                logger.info('Adding missing column zone.is_hidden (BOOLEAN)')
                db.session.execute(text('ALTER TABLE zone ADD COLUMN is_hidden BOOLEAN'))
                # Les zones existantes sont toutes visibles : sans ce défaut,
                # `is_hidden IS NULL` ferait échouer les filtres booléens stricts.
                db.session.execute(text('UPDATE zone SET is_hidden = 0 WHERE is_hidden IS NULL'))
                db.session.commit()
            if existing_cols and 'is_folder' not in existing_cols:
                logger.info('Adding missing column zone.is_folder (BOOLEAN)')
                db.session.execute(text('ALTER TABLE zone ADD COLUMN is_folder BOOLEAN'))
                db.session.execute(text('UPDATE zone SET is_folder = 0 WHERE is_folder IS NULL'))
                db.session.commit()
        except Exception as error:
            logger.error('SQLite migration error (zone): %s', error)
            db.session.rollback()

        try:
            logger.info('Running lightweight SQLite migrations for earthcoach_result columns...')
            existing_cols = set()
            res = db.session.execute(text("PRAGMA table_info('earthcoach_result')"))
            for row in res:
                existing_cols.add(row[1])

            # Ne rien faire si la table n'existe pas : create_all() vient de la
            # créer avec le schéma complet. Sur une base ancienne, on ajoute la
            # colonne qui sépare les corrections utilisateur des propositions IA.
            if existing_cols and 'edited_proposals' not in existing_cols:
                logger.info('Adding missing column earthcoach_result.edited_proposals (JSON)')
                db.session.execute(text('ALTER TABLE earthcoach_result ADD COLUMN edited_proposals JSON'))
                db.session.commit()
            # La reponse finale generee est rattachee au resultat source pour
            # rester disponible dans le dossier apres fermeture du chat.
            if existing_cols and 'final_answer' not in existing_cols:
                logger.info('Adding missing column earthcoach_result.final_answer (TEXT)')
                db.session.execute(text('ALTER TABLE earthcoach_result ADD COLUMN final_answer TEXT'))
                db.session.commit()
            # Version de controle du message final, dans la langue de l'utilisateur.
            if existing_cols and 'final_answer_control' not in existing_cols:
                logger.info('Adding missing column earthcoach_result.final_answer_control (TEXT)')
                db.session.execute(text('ALTER TABLE earthcoach_result ADD COLUMN final_answer_control TEXT'))
                db.session.commit()
            # Message genere, conserve a part des retouches de l'utilisateur.
            if existing_cols and 'final_answer_generated' not in existing_cols:
                logger.info('Adding missing column earthcoach_result.final_answer_generated (TEXT)')
                db.session.execute(text('ALTER TABLE earthcoach_result ADD COLUMN final_answer_generated TEXT'))
                db.session.commit()
            # Resultat de reference, un seul par geocache.
            if existing_cols and 'is_reference' not in existing_cols:
                logger.info('Adding missing column earthcoach_result.is_reference (BOOLEAN)')
                db.session.execute(text('ALTER TABLE earthcoach_result ADD COLUMN is_reference BOOLEAN NOT NULL DEFAULT 0'))
                db.session.commit()
            # Log public prepare depuis le resultat.
            if existing_cols and 'log_draft' not in existing_cols:
                logger.info('Adding missing column earthcoach_result.log_draft (TEXT)')
                db.session.execute(text('ALTER TABLE earthcoach_result ADD COLUMN log_draft TEXT'))
                db.session.commit()
        except Exception as error:
            logger.error('SQLite migration error (earthcoach_result): %s', error)
            db.session.rollback()

        try:
            logger.info('Running lightweight SQLite migrations for geocache_logging_task columns...')
            existing_cols = set()
            res = db.session.execute(text("PRAGMA table_info('geocache_logging_task')"))
            for row in res:
                existing_cols.add(row[1])

            # Les consignes photo (« photo de vous avec le panneau ») se
            # distinguent des questions : les taches existantes sont des questions.
            if existing_cols and 'kind' not in existing_cols:
                logger.info('Adding missing column geocache_logging_task.kind (VARCHAR(16))')
                db.session.execute(text("ALTER TABLE geocache_logging_task ADD COLUMN kind VARCHAR(16) NOT NULL DEFAULT 'question'"))
                db.session.commit()
        except Exception as error:
            logger.error('SQLite migration error (geocache_logging_task): %s', error)
            db.session.rollback()

        try:
            # Épinglage des notes du carnet : vit sur la liaison (cache, note).
            existing_cols = {row[1] for row in db.session.execute(text("PRAGMA table_info('geocache_note')"))}
            if existing_cols and 'pinned_at' not in existing_cols:
                logger.info('Adding missing column geocache_note.pinned_at (DATETIME)')
                db.session.execute(text('ALTER TABLE geocache_note ADD COLUMN pinned_at DATETIME'))
                db.session.commit()
        except Exception as error:
            logger.error('SQLite migration error (geocache_note): %s', error)
            db.session.rollback()

        try:
            default_zone = Zone.query.filter_by(name='default').first()
            if default_zone is None:
                default_zone = Zone(name='default', description='Default zone')
                db.session.add(default_zone)
                db.session.commit()
            else:
                logger.info('Default zone already exists')
        except Exception as error:
            logger.error('Error creating default zone: %s', error)
            db.session.rollback()

        try:
            # La zone technique « Amis » est créée au démarrage, comme la zone
            # « default » : masquée, elle ne coûte rien, et l'utilisateur qui
            # active la préférence « Zone « Amis » visible » doit la voir
            # apparaître — même vide, et même s'il n'a jamais lancé d'import.
            from .services.geocaching_friend_finds import get_or_create_friends_zone
            get_or_create_friends_zone()
        except Exception as error:
            logger.error('Error creating the friends zone: %s', error)
            db.session.rollback()

        # Index de recherche plein-texte (FTS5) : création, amorçage et
        # enregistrement des événements ORM de synchronisation.
        from .search_index import ensure_search_index
        ensure_search_index(db)


def run_geocache_images_v2_backfill_once(app_config_model) -> None:
    current_version = app_config_model.get_value(GEOCACHE_IMAGES_V2_BACKFILL_KEY)
    if current_version == GEOCACHE_IMAGES_V2_BACKFILL_VERSION:
        logger.info('Skipping geocache image v2 backfill (already completed)')
        return

    try:
        from .geocaches.image_sync import ensure_images_v2_for_all_geocaches

        created = ensure_images_v2_for_all_geocaches()
        app_config_model.set_value(GEOCACHE_IMAGES_V2_BACKFILL_KEY, GEOCACHE_IMAGES_V2_BACKFILL_VERSION)
        db.session.commit()
        logger.info('Geocache image v2 backfill completed (created=%s)', created)
    except Exception as error:
        logger.error('GeocacheImage backfill error: %s', error)
        db.session.rollback()
