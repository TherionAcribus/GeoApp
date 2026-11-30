from __future__ import annotations

import logging
import re
import unicodedata
from datetime import datetime, timezone

from flask import Blueprint, jsonify, request

from ..database import db
from ..geocaches.image_sync import ensure_images_v2_for_geocache
from ..geocaches.models import (
    EarthCoachImageContext,
    EarthCoachImageGroup,
    EarthCoachImageGroupMember,
    EarthCoachResult,
    EarthCoachWorkspace,
    Geocache,
    GeocacheImage,
    GeocacheLoggingTask,
    GeocacheWaypoint,
    UserObservation,
    UserObservationImage,
)

bp = Blueprint('earthcoach_workspace', __name__)
logger = logging.getLogger(__name__)

_GROUP_ROLES = {'overview', 'detail', 'masked', 'original', 'before', 'after', 'other'}
_ACTIONS = {'analyze', 'resolve'}
_PROPOSAL_STATES = {'ready', 'partial', 'missing'}
_PROPOSAL_CONFIDENCES = {'high', 'medium', 'low'}
_PROPOSAL_QUESTION_TYPES = {'knowledge', 'photo', 'field'}
_PROPOSAL_BASIS = {'observation', 'photo', 'listing', 'geology', 'tool'}


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _required_int(value: object, field_name: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f'{field_name} must be an integer') from None


def _optional_int(value: object, field_name: str) -> int | None:
    if value is None or value == '':
        return None
    return _required_int(value, field_name)


def _load_geocache(geocache_id: int) -> Geocache | None:
    return db.session.get(Geocache, geocache_id)


def _question_key(value: str) -> str:
    """Cle de comparaison des questions, identique a celle du blueprint
    logging_tasks: casse, accents et espaces ne font pas une question differente."""
    normalized = (
        unicodedata.normalize('NFKD', value)
        .encode('ascii', 'ignore')
        .decode('ascii')
        .strip()
        .lower()
    )
    return re.sub(r'\s+', ' ', normalized)


def _normalize_proposal(item: dict) -> None:
    """Le modele renvoie parfois des statuts ou des types hors contrat: la
    capture corrige plutot que de perdre la reponse. Le PATCH (corrections
    humaines) reste strict et ne passe pas par ici."""
    status = str(item.get('status') or '').strip().lower()
    if status not in _PROPOSAL_STATES:
        status = 'missing'
    # Un statut 'ready' sans reponse est incoherent: on degrade a 'partial'
    # plutot que d'autoriser un report qui echouerait de toute facon.
    if status == 'ready' and not _optional_text(item.get('answer')):
        status = 'partial'
    item['status'] = status
    confidence = str(item.get('confidence') or '').strip().lower()
    item['confidence'] = confidence if confidence in _PROPOSAL_CONFIDENCES else 'low'
    # question_type et basis ne sont ajoutes que s'ils etaient presents: les
    # propositions anciennes comme les corrections ne gagnent pas de cles vides.
    if 'question_type' in item:
        question_type = str(item.get('question_type') or '').strip().lower()
        item['question_type'] = question_type if question_type in _PROPOSAL_QUESTION_TYPES else None
    if 'basis' in item:
        basis = item.get('basis')
        if isinstance(basis, list):
            cleaned = [str(entry).strip().lower() for entry in basis]
            item['basis'] = [entry for entry in cleaned if entry in _PROPOSAL_BASIS] or None
        else:
            item['basis'] = None
    # Champs texte: les chaines sont nettoyees, tout le reste retombe a None
    # plutot que de stocker un type que l'UI n'attend pas.
    if 'question_number' in item:
        try:
            number = int(item.get('question_number'))
        except (TypeError, ValueError):
            number = 0
        item['question_number'] = number if number > 0 else None
    for key in ('question', 'answer', 'missing', 'question_translation', 'reasoning', 'location'):
        if key in item:
            item[key] = _optional_text(item[key]) if isinstance(item[key], str) else None


def _validate_proposals(value: object, *, normalize: bool = False) -> list[dict]:
    """Une proposition non objet (null, string) passerait sinon en base et
    casserait l'affichage du dossier terrain. Avec `normalize` (capture IA),
    les champs hors contrat sont corriges plutot que rejetes."""
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ValueError('proposals must be a list of objects')
    # `missing` arrive parfois en liste depuis le modele: on la replie en texte
    # plutot que de stocker une forme que ni l'UI ni le controle d'apply ne lisent.
    for item in value:
        missing = item.get('missing')
        if isinstance(missing, list):
            item['missing'] = '\n'.join(str(entry) for entry in missing if str(entry).strip()) or None
        if normalize:
            _normalize_proposal(item)
    return value


def _proposal_task_id(item: dict) -> int | None:
    """task_id numerique d'une proposition; tolere les formes 'logging-task-5'."""
    match = re.search(r'(\d+)$', str(item.get('task_id') or ''))
    return int(match.group(1)) if match else None


def _proposal_index(items: list, proposal: dict) -> int:
    """Index de la proposition de meme question dans `items` : par task_id
    d'abord, par texte de question ensuite, -1 si aucune ne correspond."""
    task_id = _proposal_task_id(proposal)
    question_key = _question_key(str(proposal.get('question') or ''))
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        if task_id is not None:
            if _proposal_task_id(item) == task_id:
                return index
        elif question_key and _question_key(str(item.get('question') or '')) == question_key:
            return index
    return -1


def _targeted_proposal_index(items: list, proposal: dict, target_index: int | None) -> int:
    """Index a remplacer lors d'une reprise ciblee. La position envoyee par
    le dossier prime : deux stations peuvent poser la meme question mot pour
    mot, et sans task_id (questions non enregistrees) le texte designerait
    toujours la premiere. Elle n'est ecartee que si son task_id contredit
    celui de la proposition recapturee."""
    if target_index is not None and 0 <= target_index < len(items) and isinstance(items[target_index], dict):
        expected = _proposal_task_id(items[target_index])
        received = _proposal_task_id(proposal)
        if expected is None or received is None or expected == received:
            return target_index
    return _proposal_index(items, proposal)


def _snapshot_task(snapshot: object, task_id: int) -> dict | None:
    """Retrouve la tache telle qu'elle etait quand le resultat a ete genere.
    Les taches du dossier portent des ids 'logging-task-N'."""
    if not isinstance(snapshot, dict):
        return None
    tasks = snapshot.get('loggingTasks') or snapshot.get('logging_tasks') or []
    if not isinstance(tasks, list):
        return None
    for item in tasks:
        if not isinstance(item, dict):
            continue
        match = re.search(r'(\d+)$', str(item.get('id') or ''))
        if match and int(match.group(1)) == task_id:
            return item
    return None


def _task_stale_since_snapshot(snapshot_task: dict, task: GeocacheLoggingTask) -> bool:
    """La proposition ne repond plus a la question actuelle si le texte, la
    consigne ou l'exigence photo ont change depuis la generation. Les champs
    absents de l'instantane (anciens dossiers) ne rendent pas la tache perimee."""
    snapshot_question = _optional_text(snapshot_task.get('question'))
    if snapshot_question is not None and _question_key(snapshot_question) != _question_key(task.question or ''):
        return True
    if 'guidance' in snapshot_task:
        if _question_key(str(snapshot_task.get('guidance') or '')) != _question_key(task.guidance or ''):
            return True
    snapshot_photo = snapshot_task.get('requiresPhoto', snapshot_task.get('requires_photo'))
    if snapshot_photo is not None and bool(snapshot_photo) != bool(task.requires_photo):
        return True
    return False


def _effective_proposals(result: EarthCoachResult) -> list:
    """La version corrigee par l'utilisateur prime sur la version brute IA."""
    if result.edited_proposals is not None:
        return result.edited_proposals
    return result.proposals or []


def _is_personal_image(image: GeocacheImage) -> bool:
    return (image.source_url or '').startswith('geoapp-upload://')


def _default_contexts(geocache_id: int, images: list[GeocacheImage]) -> list[dict]:
    observation_ids = {
        observation.id
        for observation in UserObservation.query.filter_by(geocache_id=geocache_id).all()
    }
    linked_rows = (
        UserObservationImage.query
        .filter(UserObservationImage.observation_id.in_(observation_ids))
        .all()
        if observation_ids else []
    )
    linked_by_image: dict[int, int] = {}
    for link in linked_rows:
        if link.image_id not in linked_by_image:
            linked_by_image[link.image_id] = link.observation_id

    return [
        {
            'id': None,
            'image_id': image.id,
            'included': _is_personal_image(image),
            'comment': None,
            'waypoint_id': None,
            'observation_id': linked_by_image.get(image.id),
            'position': index,
        }
        for index, image in enumerate(images)
    ]


def serialize_workspace(geocache: Geocache) -> dict:
    images = (
        GeocacheImage.query
        .filter_by(geocache_id=geocache.id)
        .order_by(GeocacheImage.id.asc())
        .all()
    )
    workspace = db.session.get(EarthCoachWorkspace, geocache.id)
    if workspace is None:
        return {
            'geocache_id': geocache.id,
            'version': 0,
            'exists': False,
            'general_comment': None,
            'selected_language': None,
            'description_fingerprint': None,
            'image_contexts': _default_contexts(geocache.id, images),
            'groups': [],
            'created_at': None,
            'updated_at': None,
        }

    contexts = (
        EarthCoachImageContext.query
        .filter_by(geocache_id=geocache.id)
        .order_by(EarthCoachImageContext.position.asc(), EarthCoachImageContext.id.asc())
        .all()
    )
    existing_image_ids = {context.image_id for context in contexts}
    serialized_contexts = [
        {
            'id': context.id,
            'image_id': context.image_id,
            'included': bool(context.included),
            'comment': context.comment,
            'waypoint_id': context.waypoint_id,
            'observation_id': context.observation_id,
            'position': context.position,
        }
        for context in contexts
    ]
    next_position = max((item['position'] for item in serialized_contexts), default=-1) + 1
    for image in images:
        if image.id not in existing_image_ids:
            serialized_contexts.append({
                'id': None,
                'image_id': image.id,
                'included': _is_personal_image(image),
                'comment': None,
                'waypoint_id': None,
                'observation_id': None,
                'position': next_position,
            })
            next_position += 1

    groups = (
        EarthCoachImageGroup.query
        .filter_by(geocache_id=geocache.id)
        .order_by(EarthCoachImageGroup.position.asc(), EarthCoachImageGroup.id.asc())
        .all()
    )
    return {
        'geocache_id': geocache.id,
        'version': workspace.version,
        'exists': True,
        'general_comment': workspace.general_comment,
        'selected_language': workspace.selected_language,
        'description_fingerprint': workspace.description_fingerprint,
        'image_contexts': serialized_contexts,
        'groups': [
            {
                'id': group.id,
                'title': group.title,
                'instruction': group.instruction,
                'waypoint_id': group.waypoint_id,
                'position': group.position,
                'members': [
                    {
                        'image_id': member.image_id,
                        'role': member.role,
                        'position': member.position,
                    }
                    for member in group.members
                ],
            }
            for group in groups
        ],
        'created_at': workspace.created_at.isoformat() if workspace.created_at else None,
        'updated_at': workspace.updated_at.isoformat() if workspace.updated_at else None,
    }


def _validated_related_ids(geocache_id: int, rows: list[dict], groups: list[dict]):
    image_ids = {
        _required_int(item.get('image_id'), 'image_id')
        for item in rows
        if isinstance(item, dict)
    }
    for group in groups:
        for member in group.get('members') or []:
            if not isinstance(member, dict):
                raise ValueError('group members must be objects')
            image_ids.add(_required_int(member.get('image_id'), 'image_id'))

    images = GeocacheImage.query.filter(GeocacheImage.id.in_(image_ids)).all() if image_ids else []
    if {image.id for image in images} != image_ids or any(image.geocache_id != geocache_id for image in images):
        raise ValueError('all images must belong to this geocache')

    waypoint_ids = set()
    observation_ids = set()
    for item in rows:
        waypoint_id = _optional_int(item.get('waypoint_id'), 'waypoint_id')
        observation_id = _optional_int(item.get('observation_id'), 'observation_id')
        if waypoint_id is not None:
            waypoint_ids.add(waypoint_id)
        if observation_id is not None:
            observation_ids.add(observation_id)
    for group in groups:
        waypoint_id = _optional_int(group.get('waypoint_id'), 'waypoint_id')
        if waypoint_id is not None:
            waypoint_ids.add(waypoint_id)

    waypoints = GeocacheWaypoint.query.filter(GeocacheWaypoint.id.in_(waypoint_ids)).all() if waypoint_ids else []
    if {item.id for item in waypoints} != waypoint_ids or any(item.geocache_id != geocache_id for item in waypoints):
        raise ValueError('all waypoints must belong to this geocache')

    observations = UserObservation.query.filter(UserObservation.id.in_(observation_ids)).all() if observation_ids else []
    if {item.id for item in observations} != observation_ids or any(item.geocache_id != geocache_id for item in observations):
        raise ValueError('all observations must belong to this geocache')


@bp.get('/api/geocaches/<int:geocache_id>/earthcoach-workspace')
def get_workspace(geocache_id: int):
    geocache = _load_geocache(geocache_id)
    if not geocache:
        return jsonify({'error': 'Geocache not found'}), 404
    ensure_images_v2_for_geocache(geocache)
    db.session.commit()
    return jsonify({'workspace': serialize_workspace(geocache)})


@bp.put('/api/geocaches/<int:geocache_id>/earthcoach-workspace')
def put_workspace(geocache_id: int):
    try:
        geocache = _load_geocache(geocache_id)
        if not geocache:
            return jsonify({'error': 'Geocache not found'}), 404
        data = request.get_json(silent=True) or {}
        expected_version = _required_int(data.get('version'), 'version')
        image_contexts = data.get('image_contexts') or []
        groups = data.get('groups') or []
        if not isinstance(image_contexts, list) or not all(isinstance(item, dict) for item in image_contexts):
            raise ValueError('image_contexts must be a list of objects')
        if not isinstance(groups, list) or not all(isinstance(item, dict) for item in groups):
            raise ValueError('groups must be a list of objects')
        _validated_related_ids(geocache_id, image_contexts, groups)

        workspace = db.session.get(EarthCoachWorkspace, geocache_id)
        current_version = workspace.version if workspace else 0
        if expected_version != current_version:
            return jsonify({
                'error': 'EarthCoach workspace has changed',
                'workspace': serialize_workspace(geocache),
            }), 409

        if workspace is None:
            workspace = EarthCoachWorkspace(geocache_id=geocache_id, version=1)
            db.session.add(workspace)
        else:
            workspace.version += 1
        workspace.general_comment = _optional_text(data.get('general_comment'))
        workspace.selected_language = _optional_text(data.get('selected_language'))
        workspace.description_fingerprint = _optional_text(data.get('description_fingerprint'))
        workspace.updated_at = datetime.now(timezone.utc)

        existing_contexts = {
            context.image_id: context
            for context in EarthCoachImageContext.query.filter_by(geocache_id=geocache_id).all()
        }
        submitted_ids = set()
        for index, item in enumerate(image_contexts):
            image_id = _required_int(item.get('image_id'), 'image_id')
            if image_id in submitted_ids:
                raise ValueError('each image may appear only once in image_contexts')
            submitted_ids.add(image_id)
            context = existing_contexts.get(image_id)
            if context is None:
                context = EarthCoachImageContext(geocache_id=geocache_id, image_id=image_id)
                db.session.add(context)
            context.included = bool(item.get('included'))
            context.comment = _optional_text(item.get('comment'))
            context.waypoint_id = _optional_int(item.get('waypoint_id'), 'waypoint_id')
            context.observation_id = _optional_int(item.get('observation_id'), 'observation_id')
            position = _optional_int(item.get('position'), 'position')
            context.position = position if position is not None else index

        for image_id, context in existing_contexts.items():
            if image_id not in submitted_ids:
                db.session.delete(context)

        previous_group_ids = [
            group_id
            for (group_id,) in db.session.query(EarthCoachImageGroup.id).filter_by(geocache_id=geocache_id).all()
        ]
        if previous_group_ids:
            EarthCoachImageGroupMember.query.filter(
                EarthCoachImageGroupMember.group_id.in_(previous_group_ids)
            ).delete(synchronize_session=False)
        EarthCoachImageGroup.query.filter_by(geocache_id=geocache_id).delete(synchronize_session=False)
        db.session.flush()
        for group_index, item in enumerate(groups):
            title = str(item.get('title') or '').strip()
            if not title:
                raise ValueError('group title is required')
            group = EarthCoachImageGroup(
                geocache_id=geocache_id,
                title=title,
                instruction=_optional_text(item.get('instruction')),
                waypoint_id=_optional_int(item.get('waypoint_id'), 'waypoint_id'),
                position=(
                    _optional_int(item.get('position'), 'position')
                    if item.get('position') not in (None, '')
                    else group_index
                ),
            )
            db.session.add(group)
            db.session.flush()
            seen_members = set()
            for member_index, member in enumerate(item.get('members') or []):
                image_id = _required_int(member.get('image_id'), 'image_id')
                if image_id in seen_members:
                    raise ValueError('an image may appear only once in a group')
                seen_members.add(image_id)
                role = str(member.get('role') or 'other').strip().lower()
                if role not in _GROUP_ROLES:
                    raise ValueError(f'role must be one of: {", ".join(sorted(_GROUP_ROLES))}')
                db.session.add(EarthCoachImageGroupMember(
                    group_id=group.id,
                    image_id=image_id,
                    role=role,
                    position=(
                        _optional_int(member.get('position'), 'position')
                        if member.get('position') not in (None, '')
                        else member_index
                    ),
                ))

        db.session.commit()
        return jsonify({'workspace': serialize_workspace(geocache)})
    except ValueError as error:
        db.session.rollback()
        return jsonify({'error': str(error)}), 400
    except Exception as error:  # pragma: no cover
        logger.error('Error saving EarthCoach workspace %s: %s', geocache_id, error)
        db.session.rollback()
        raise


@bp.get('/api/geocaches/<int:geocache_id>/earthcoach-results')
def list_results(geocache_id: int):
    if not _load_geocache(geocache_id):
        return jsonify({'error': 'Geocache not found'}), 404
    results = (
        EarthCoachResult.query
        .filter_by(geocache_id=geocache_id)
        # Le resultat de reference d'abord : c'est lui que le dossier ouvre.
        .order_by(EarthCoachResult.is_reference.desc(), EarthCoachResult.created_at.desc(), EarthCoachResult.id.desc())
        .all()
    )
    return jsonify({'results': [result.to_dict(include_snapshot=False) for result in results]})


@bp.post('/api/geocaches/<int:geocache_id>/earthcoach-results')
def capture_result(geocache_id: int):
    try:
        if not _load_geocache(geocache_id):
            return jsonify({'error': 'Geocache not found'}), 404
        data = request.get_json(silent=True) or {}
        request_id = str(data.get('request_id') or '').strip()
        action = str(data.get('action') or '').strip().lower()
        if not request_id:
            return jsonify({'error': 'request_id is required'}), 400
        if action not in _ACTIONS:
            return jsonify({'error': 'action must be analyze or resolve'}), 400
        proposals = _validate_proposals(data.get('proposals') or [], normalize=True)
        context_snapshot = data.get('context_snapshot') or {}
        if not isinstance(context_snapshot, dict):
            return jsonify({'error': 'context_snapshot must be an object'}), 400

        result = EarthCoachResult.query.filter_by(request_id=request_id).first()
        if result is None:
            result = EarthCoachResult(
                geocache_id=geocache_id,
                request_id=request_id,
                action=action,
                session_id=_optional_text(data.get('session_id')),
                context_snapshot=context_snapshot,
                proposals=proposals,
                markdown=_optional_text(data.get('markdown')),
            )
            db.session.add(result)
        else:
            if result.geocache_id != geocache_id or result.action != action:
                return jsonify({'error': 'request_id already belongs to another EarthCoach request'}), 409
            # Seule la version IA est recrite : les corrections de
            # `edited_proposals` survivent a une recapture du meme request_id.
            if proposals:
                result.proposals = proposals
            if data.get('markdown') is not None:
                result.markdown = _optional_text(data.get('markdown'))
            if data.get('session_id') is not None:
                result.session_id = _optional_text(data.get('session_id'))
        db.session.commit()
        return jsonify({'result': result.to_dict()}), 201
    except ValueError as error:
        db.session.rollback()
        return jsonify({'error': str(error)}), 400
    except Exception as error:  # pragma: no cover
        logger.error('Error capturing EarthCoach result for %s: %s', geocache_id, error)
        db.session.rollback()
        raise


@bp.patch('/api/earthcoach-results/<int:result_id>')
def update_result(result_id: int):
    result = db.session.get(EarthCoachResult, result_id)
    if not result:
        return jsonify({'error': 'EarthCoach result not found'}), 404
    data = request.get_json(silent=True) or {}
    if 'proposals' in data:
        # Le PATCH est le canal des corrections humaines : il ecrit dans
        # `edited_proposals` et laisse la version IA d'origine intacte.
        try:
            edited = _validate_proposals(data.get('proposals') or [])
            for item in edited:
                status = item.get('status')
                if status is not None and str(status).strip().lower() not in _PROPOSAL_STATES:
                    raise ValueError('proposal status must be ready, partial or missing')
            result.edited_proposals = edited
        except ValueError as error:
            return jsonify({'error': str(error)}), 400
    if 'markdown' in data:
        result.markdown = _optional_text(data.get('markdown'))
    if 'final_answer' in data:
        previous = result.final_answer
        result.final_answer = _optional_text(data.get('final_answer'))
        if data.get('final_answer_edited'):
            # Retouche a la main : le message genere et sa version de controle
            # restent tels quels, l'interface signale l'ecart. Un resultat
            # anterieur a cette colonne prend son message d'avant comme reference.
            if result.final_answer_generated is None:
                result.final_answer_generated = previous
        else:
            # Nouvelle generation : elle devient la reference, et un message
            # sans version de controle rend l'ancienne perimee.
            result.final_answer_generated = result.final_answer
            if 'final_answer_control' not in data:
                result.final_answer_control = None
    if 'final_answer_control' in data:
        result.final_answer_control = _optional_text(data.get('final_answer_control'))
    if 'log_draft' in data:
        result.log_draft = _optional_text(data.get('log_draft'))
    if 'is_reference' in data:
        if data.get('is_reference'):
            # Une seule reference par geocache : marquer celle-ci la retire aux autres.
            (
                EarthCoachResult.query
                .filter(EarthCoachResult.geocache_id == result.geocache_id, EarthCoachResult.id != result.id)
                .update({'is_reference': False}, synchronize_session=False)
            )
            result.is_reference = True
        else:
            result.is_reference = False
    db.session.commit()
    return jsonify({'result': result.to_dict()})


@bp.delete('/api/earthcoach-results/<int:result_id>')
def delete_result(result_id: int):
    result = db.session.get(EarthCoachResult, result_id)
    if not result:
        return jsonify({'error': 'EarthCoach result not found'}), 404
    db.session.delete(result)
    db.session.commit()
    return jsonify({'deleted': result_id})


@bp.post('/api/earthcoach-results/<int:result_id>/apply')
def apply_result(result_id: int):
    try:
        result = db.session.get(EarthCoachResult, result_id)
        if not result:
            return jsonify({'error': 'EarthCoach result not found'}), 404
        if result.action != 'resolve':
            return jsonify({'error': 'Only resolve results can be applied'}), 400
        data = request.get_json(silent=True) or {}
        selected = data.get('proposal_indexes')
        if selected is None:
            selected = list(range(len(_effective_proposals(result))))
        if not isinstance(selected, list):
            return jsonify({'error': 'proposal_indexes must be a list'}), 400

        applied = []
        for raw_index in selected:
            index = _required_int(raw_index, 'proposal index')
            proposals = _effective_proposals(result)
            if index < 0 or index >= len(proposals):
                raise ValueError('proposal index is out of range')
            proposal = proposals[index]
            if not isinstance(proposal, dict):
                raise ValueError('proposal must be an object')
            state = str(proposal.get('status') or '').strip().lower()
            answer = str(proposal.get('answer') or '').strip()
            missing = proposal.get('missing')
            # `missing` doit etre une chaine : toute autre valeur non vide
            # (liste, objet...) signifie qu'il reste quand meme des elements.
            has_missing = bool(missing.strip()) if isinstance(missing, str) else bool(missing)
            if state not in _PROPOSAL_STATES:
                raise ValueError('proposal status must be ready, partial or missing')
            if state != 'ready' or not answer or has_missing:
                raise ValueError('only complete ready proposals can be applied')
            task_id = _required_int(proposal.get('task_id'), 'task_id')
            task = GeocacheLoggingTask.query.filter_by(id=task_id, geocache_id=result.geocache_id).first()
            if not task:
                raise ValueError('task_id does not belong to this geocache')
            # La question a ete re-ecrite (texte, consigne ou exigence photo)
            # depuis la generation du resultat: la proposition ne repond plus
            # a la tache actuelle, on refuse le report plutot que d'appliquer
            # une reponse perimee.
            snapshot_task = _snapshot_task(result.context_snapshot, task_id)
            if snapshot_task is not None and _task_stale_since_snapshot(snapshot_task, task):
                raise ValueError('the logging task changed since this result was generated; re-run the resolution')
            task.answer = answer
            task.status = 'answered'
            applied.append(task.to_dict())

        db.session.commit()
        return jsonify({'applied': applied})
    except ValueError as error:
        db.session.rollback()
        return jsonify({'error': str(error)}), 400
    except Exception as error:  # pragma: no cover
        logger.error('Error applying EarthCoach result %s: %s', result_id, error)
        db.session.rollback()
        raise


@bp.post('/api/earthcoach-results/<int:result_id>/proposals')
def merge_result_proposal(result_id: int):
    """Reprise ciblee (approfondir / contester / reponse de l'utilisateur) :
    la nouvelle proposition remplace celle de la meme question dans le
    resultat existant - version IA et version corrigee - sans creer de
    resultat supplementaire. `proposal_index` designe la proposition visee ;
    sans lui, elle est retrouvee par task_id puis par texte. Le texte visible
    de la reponse s'ajoute au Markdown du resultat."""
    try:
        result = db.session.get(EarthCoachResult, result_id)
        if not result:
            return jsonify({'error': 'EarthCoach result not found'}), 404
        data = request.get_json(silent=True) or {}
        proposal_data = data.get('proposal')
        markdown_append = _optional_text(data.get('markdown_append'))
        target_index = _optional_int(data.get('proposal_index'), 'proposal_index')
        if proposal_data is None and not markdown_append:
            return jsonify({'error': 'proposal or markdown_append is required'}), 400
        if proposal_data is not None:
            if not isinstance(proposal_data, dict):
                return jsonify({'error': 'proposal must be an object'}), 400
            proposal = _validate_proposals([proposal_data], normalize=True)[0]

            def _merge(items: list) -> list:
                items = list(items)
                index = _targeted_proposal_index(items, proposal, target_index)
                if index >= 0:
                    replacement = dict(proposal)
                    # Le modele omet souvent l'identite de la question : on
                    # garde celle de la proposition remplacee (sans task_id le
                    # report serait refuse, sans numero ni lieu les stations
                    # homonymes redeviendraient indiscernables).
                    previous = items[index] if isinstance(items[index], dict) else {}
                    for key in ('task_id', 'question_number', 'location'):
                        if replacement.get(key) in (None, '') and previous.get(key) not in (None, ''):
                            replacement[key] = previous[key]
                    items[index] = replacement
                elif target_index is not None:
                    # Une reprise ciblee ne porte que sur une question : une
                    # proposition qui ne correspond a rien serait un doublon.
                    # Le refus revient au modele, qui peut recapturer.
                    raise ValueError(
                        'the recaptured proposal matches neither the targeted question '
                        'nor any other question of this result; capture it again for the targeted question'
                    )
                else:
                    items.append(proposal)
                return items

            result.proposals = _merge(result.proposals or [])
            # La version corrigee existe deja: la reprise remplace la meme
            # question la-bas aussi, sans toucher aux autres corrections.
            if result.edited_proposals:
                result.edited_proposals = _merge(result.edited_proposals)
        if markdown_append:
            existing = (result.markdown or '').rstrip()
            result.markdown = f'{existing}\n\n---\n\n{markdown_append}' if existing else markdown_append
        db.session.commit()
        return jsonify({'result': result.to_dict()})
    except ValueError as error:
        db.session.rollback()
        return jsonify({'error': str(error)}), 400
    except Exception as error:  # pragma: no cover
        logger.error('Error merging EarthCoach proposal %s: %s', result_id, error)
        db.session.rollback()
        raise
