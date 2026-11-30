"""
Gestionnaire de plugins pour MysterAI.

Le PluginManager est responsable de :
- Découvrir les plugins dans plugins/official/ et plugins/custom/
- Valider leur conformité au schéma JSON
- Enregistrer/mettre à jour les métadonnées en base de données
- Charger les plugins de manière lazy (on-demand)
- Gérer le cache des plugins chargés
- Exécuter les plugins et normaliser leurs sorties
"""

import os
import re
import copy
import json
import time
import hashlib
import threading
import importlib.metadata
from typing import Dict, List, Optional, Any, Tuple
from pathlib import Path
from datetime import datetime

from contextlib import contextmanager

from loguru import logger
import jsonschema

from ..database import db
from .models import Plugin, PluginUsageStat
from .executor import (
    TextHandlingError,
    apply_text_handling,
    normalize_plugin_result,
    plugin_execution_depth,
    score_plugin_results,
    scoring_context_from_inputs,
    validate_plugin_inputs,
)
from .wrappers import (
    create_plugin_wrapper,
    PluginMetadata,
    PluginType,
    PluginInterface
)
from ..utils.preferences import get_value_or_default


class PluginManager:
    """
    Gestionnaire central des plugins.
    
    Attributes:
        plugins_dir (str): Répertoire racine des plugins
        app: Instance de l'application Flask
        loaded_plugins (dict): Cache des plugins chargés en mémoire
        _schema (dict): Schéma JSON de validation
        _loading_errors (dict): Erreurs de chargement par plugin
    """
    
    def __init__(self, plugins_dir: str, app=None):
        """
        Initialise le gestionnaire de plugins.
        
        Args:
            plugins_dir (str): Chemin vers le répertoire racine des plugins
            app: Instance de l'application Flask (optionnel)
        """
        self.plugins_dir = Path(plugins_dir)
        self.app = app
        self.loaded_plugins: Dict[str, Any] = {}
        self._schema: Optional[Dict] = None
        self._loading_errors: Dict[str, str] = {}
        # Verrous de chargement par plugin : évitent la double-initialisation et
        # les races sur loaded_plugins quand plusieurs threads (metasolver, batch,
        # watchdog) demandent des plugins en parallèle. Le guard protège le dict
        # de verrous lui-même ; chaque plugin a son propre verrou pour permettre
        # l'initialisation concurrente de plugins différents.
        self._load_lock_guard = threading.Lock()
        self._plugin_load_locks: Dict[str, threading.Lock] = {}
        # Cache des métadonnées sérialisées (to_dict include_metadata=True). Évite
        # une requête DB + json.loads + conversion input_types->JSON Schema à chaque
        # appel de get_plugin_info — notamment le metasolver qui l'appelle pour chacun
        # des ~84 plugins à chaque exécution. Invalidé lors de la découverte/reload.
        self._metadata_cache: Dict[str, Optional[Dict]] = {}
        self._metadata_cache_lock = threading.Lock()
        # Cache "distribution pip installée" par nom de distribution : évite
        # un importlib.metadata.distribution par plugin à chaque get_status.
        # Vidé à chaque découverte (répercute un pip install sans restart).
        self._dependency_cache: Dict[str, bool] = {}
        # Suivi de la source des plugins chargés (chemin d'entrée + mtime au
        # chargement) : permet de recharger automatiquement un plugin dont le
        # main.py a été édité (officiel comme custom — un os.path.getmtime par
        # get_plugin, coût négligeable).
        self._watched_sources: Dict[str, Any] = {}
        self.lazy_mode: bool = True
        self.default_timeout: int = 60
        self.allow_long_running: bool = False
        self.max_parallel_runs: int = 2
        # Borne d'exécutions simultanées (préférence
        # geoApp.plugins.executor.maxParallelRuns). Les appels imbriqués
        # dans le même plugin et les plugins 'meta' ne consomment pas de
        # slot : ils se bloqueraient sinon en attendant leurs propres
        # enfants dès que la limite est atteinte.
        self._exec_cond = threading.Condition()
        self._exec_running = 0
        
        # Charger le schéma de validation
        self._load_schema()
        self._load_runtime_preferences()
        
        logger.info(f"PluginManager initialisé avec répertoire: {self.plugins_dir}")
    
    # =========================================================================
    # Découverte et validation des plugins
    # =========================================================================
    
    def discover_plugins(self) -> List[Dict]:
        """
        Scanne les répertoires plugins/official/ et plugins/custom/ pour
        découvrir tous les fichiers plugin.json.
        
        - Valide chaque plugin.json contre le schéma
        - Met à jour la base de données (upsert)
        - Supprime les plugins qui n'existent plus physiquement
        - Calcule un hash pour détecter les changements
        
        Returns:
            List[Dict]: Liste des informations des plugins découverts
        """
        return self._discover_plugins_batched()

    def _discover_plugins_batched(self) -> List[Dict]:
        self._load_schema()

        # Repartir d'une ardoise vierge : sans ça, une erreur corrigée depuis
        # (plugin.json réparé, schéma élargi) reste remontée par /discover et
        # /status indéfiniment.
        self._loading_errors.clear()
        self._dependency_cache.clear()

        discovered_plugins: List[Dict] = []
        discovered_paths = set()

        def scan_sources(existing_plugins_by_name: Optional[Dict[str, Plugin]] = None) -> bool:
            db_dirty = False
            sources = {
                'official': self.plugins_dir / 'official',
                'custom': self.plugins_dir / 'custom'
            }

            candidates: List[Dict] = []

            for source_name, source_path in sources.items():
                if not source_path.exists():
                    logger.warning(f"Répertoire {source_name} non trouvé: {source_path}")
                    continue

                logger.debug(f"Scan des plugins {source_name} dans: {source_path}")

                for plugin_json_path in sorted(source_path.rglob('plugin.json')):
                    plugin_dir = plugin_json_path.parent
                    discovered_paths.add(str(plugin_dir))

                    logger.debug(f"Trouvé plugin.json: {plugin_json_path}")

                    try:
                        plugin_info = self._load_and_validate_plugin(plugin_json_path, source_name)

                        if not plugin_info:
                            continue

                        plugin_info['path'] = str(plugin_dir)
                        plugin_info['source'] = source_name
                        candidates.append(plugin_info)
                    except Exception as error:
                        logger.opt(exception=error).error(
                            "Erreur lors du chargement de {}: {}",
                            plugin_json_path,
                            error,
                        )
                        self._loading_errors[str(plugin_dir)] = str(error)

            for plugin_info in self._resolve_duplicate_names(candidates):
                if existing_plugins_by_name is not None:
                    db_dirty = self._upsert_plugin_record(plugin_info, existing_plugins_by_name) or db_dirty

                discovered_plugins.append(plugin_info)

                logger.info(
                    f"Plugin découvert: {plugin_info['name']} v{plugin_info['version']} "
                    f"({plugin_info['source']})"
                )

            if existing_plugins_by_name is not None:
                db_dirty = self._cleanup_deleted_plugins_batched(discovered_paths, existing_plugins_by_name) or db_dirty

            return db_dirty

        if self.app:
            with self.app.app_context():
                existing_plugins_by_name = {
                    plugin.name: plugin
                    for plugin in Plugin.query.all()
                }
                if scan_sources(existing_plugins_by_name):
                    db.session.commit()
        else:
            scan_sources()

        # La découverte est le seul chemin qui modifie metadata_json en DB :
        # invalider tout le cache de métadonnées.
        self._invalidate_metadata_cache()

        logger.info(
            f"Découverte terminée: {len(discovered_plugins)} plugins trouvés "
            f"({len(self._loading_errors)} erreurs)"
        )

        return discovered_plugins

    def _resolve_duplicate_names(self, plugin_infos: List[Dict]) -> List[Dict]:
        """
        Départage les plugins déclarant le même ``name`` : un plugin custom
        l'emporte sur un official ; à source égale, le dossier dont le chemin
        trie en premier gagne. Les perdants sont ignorés et signalés dans
        ``_loading_errors``.

        Args:
            plugin_infos (List[Dict]): Candidats valides (path et source posés)

        Returns:
            List[Dict]: Un plugin_info par name, dans l'ordre du tri
        """
        source_rank = {'custom': 0, 'official': 1}
        winners: Dict[str, Dict] = {}

        for plugin_info in sorted(
            plugin_infos,
            key=lambda info: (
                info['name'],
                source_rank.get(info['source'], 2),
                info['path']
            )
        ):
            winner = winners.get(plugin_info['name'])
            if winner is None:
                winners[plugin_info['name']] = plugin_info
                continue

            logger.warning(
                f"Plugin en double ignoré: '{plugin_info['name']}' dans "
                f"{plugin_info['path']} ({plugin_info['source']})"
            )
            self._loading_errors[plugin_info['path']] = (
                f"Nom de plugin en double: '{plugin_info['name']}' est déjà "
                f"fourni par {winner['path']} ({winner['source']}) — dossier ignoré"
            )

        return list(winners.values())

    def _load_and_validate_plugin(
        self,
        plugin_json_path: Path,
        source: str
    ) -> Optional[Dict]:
        """
        Charge un fichier plugin.json et le valide contre le schéma.
        
        Args:
            plugin_json_path (Path): Chemin vers plugin.json
            source (str): Source du plugin ('official' ou 'custom')
            
        Returns:
            Optional[Dict]: Informations du plugin si valide, None sinon
        """
        try:
            # Charger le JSON
            with open(plugin_json_path, 'r', encoding='utf-8') as f:
                plugin_data = json.load(f)
            
            # Valider contre le schéma
            validation_error = self._schema_validation_error(plugin_data)
            if validation_error is not None:
                error_msg = f"Validation échouée: {validation_error}"
                logger.error(error_msg)
                # Enregistrer l'erreur
                plugin_dir = str(plugin_json_path.parent)
                self._loading_errors[plugin_dir] = error_msg
                return None

            # Vérifier que le point d'entrée existe réellement : sans lui le
            # plugin échouerait silencieusement au premier get_plugin (lazy
            # loading). Le signaler ici remonte l'erreur dans /discover et /status.
            entry_point = plugin_data.get('entry_point')
            if entry_point and not (plugin_json_path.parent / entry_point).is_file():
                error_msg = f"Point d'entrée introuvable: {entry_point}"
                logger.error(f"{error_msg} ({plugin_json_path.parent})")
                self._loading_errors[str(plugin_json_path.parent)] = error_msg
                return None

            # Calculer un hash pour détecter les changements
            plugin_hash = self._calculate_plugin_hash(plugin_json_path)
            plugin_data['_hash'] = plugin_hash
            
            return plugin_data
            
        except json.JSONDecodeError as e:
            error_msg = f"JSON invalide dans {plugin_json_path}: {e}"
            logger.error(error_msg)
            # Enregistrer l'erreur pour que les tests puissent la vérifier
            plugin_dir = str(plugin_json_path.parent)
            self._loading_errors[plugin_dir] = error_msg
            return None
        except Exception as e:
            error_msg = f"Erreur lecture {plugin_json_path}: {e}"
            logger.error(error_msg)
            # Enregistrer l'erreur
            plugin_dir = str(plugin_json_path.parent)
            self._loading_errors[plugin_dir] = error_msg
            return None
    
    def _validate_plugin_json(self, plugin_data: Dict) -> bool:
        """
        Valide un plugin.json contre le schéma JSON Schema.

        Args:
            plugin_data (Dict): Données du plugin à valider

        Returns:
            bool: True si valide, False sinon
        """
        return self._schema_validation_error(plugin_data) is None

    def _schema_validation_error(self, plugin_data: Dict) -> Optional[str]:
        """
        Valide un plugin.json contre le schéma et retourne la raison de
        l'échec (localisation + message jsonschema), ou None si valide.

        Args:
            plugin_data (Dict): Données du plugin à valider

        Returns:
            Optional[str]: Raison de l'échec, None si valide
        """
        if not self._schema:
            logger.warning("Schéma de validation non chargé, validation ignorée")
            return None

        try:
            jsonschema.validate(instance=plugin_data, schema=self._schema)
            logger.debug(f"Plugin {plugin_data.get('name')} validé avec succès")
            return None

        except jsonschema.ValidationError as e:
            logger.error(
                f"Erreur de validation pour plugin {plugin_data.get('name', 'unknown')}: "
                f"{e.message}"
            )
            logger.debug(f"Chemin de l'erreur: {' -> '.join(str(p) for p in e.path)}")
            location = ' -> '.join(str(p) for p in e.path)
            if location:
                return f"{location}: {e.message}"
            return e.message
        except Exception as e:
            logger.error(f"Erreur lors de la validation: {e}")
            return str(e)
    
    def _calculate_plugin_hash(self, plugin_json_path: Path) -> str:
        """
        Calcule un hash MD5 du fichier plugin.json pour détecter les modifications.
        
        Args:
            plugin_json_path (Path): Chemin vers plugin.json
            
        Returns:
            str: Hash MD5 du fichier
        """
        try:
            with open(plugin_json_path, 'rb') as f:
                file_hash = hashlib.md5(f.read()).hexdigest()
            return file_hash
        except Exception as e:
            logger.error(f"Erreur calcul hash pour {plugin_json_path}: {e}")
            return ""
    
    def _is_distribution_installed(self, requirement: str) -> bool:
        """
        Indique si une distribution pip est installée. Seul le nom de
        distribution est extrait (specifiers de version et extras ignorés —
        pas de vérification de version). Le paquet n'est JAMAIS importé
        (certaines deps comme easyocr/torch sont très lourdes).

        Args:
            requirement (str): Entrée du bloc dependencies du plugin.json

        Returns:
            bool: True si installée (ou indéterminable)
        """
        match = re.match(r'[A-Za-z0-9._-]+', requirement.strip())
        if not match:
            return True

        name = match.group(0)
        cached = self._dependency_cache.get(name)
        if cached is not None:
            return cached

        try:
            importlib.metadata.distribution(name)
            installed = True
        except importlib.metadata.PackageNotFoundError:
            installed = False
        except Exception as e:
            # En cas de doute, ne pas faussement alarmer
            logger.debug(f"Vérification de la dépendance {name} impossible: {e}")
            installed = True

        self._dependency_cache[name] = installed
        return installed

    def _missing_dependencies(
        self,
        dependencies: Any,
        plugins_by_name: Dict[str, Plugin]
    ) -> List[str]:
        """
        Retourne les dépendances non satisfaites : distribution pip absente,
        ou plugin requis désactivé (le nom d'un plugin connu prime sur une
        distribution homonyme). Ordre déclaré préservé, sans doublon.

        Args:
            dependencies: Valeur du champ dependencies du plugin.json
            plugins_by_name (Dict[str, Plugin]): Plugins connus par name

        Returns:
            List[str]: Dépendances manquantes (avertissement, jamais bloquant)
        """
        if not isinstance(dependencies, list):
            return []

        missing: List[str] = []
        for dep in dependencies:
            if not isinstance(dep, str) or not dep.strip():
                continue

            dep = dep.strip()
            plugin_row = plugins_by_name.get(dep)
            if plugin_row is not None:
                if plugin_row.enabled:
                    continue
                entry = f"{dep} (plugin désactivé)"
            elif not self._is_distribution_installed(dep):
                entry = dep
            else:
                continue

            if entry not in missing:
                missing.append(entry)

        return missing

    def _missing_dependencies_for(self, plugin_name: str) -> List[str]:
        """
        Dépendances manquantes d'un plugin, pour l'avertissement d'exécution.
        N'interroge la DB que si le plugin déclare des dépendances.

        Returns:
            List[str]: Dépendances manquantes ([] sans app ou sur erreur)
        """
        if not self.app:
            return []

        try:
            info = self.get_plugin_info(plugin_name)
            metadata = (info or {}).get('metadata') or {}
            dependencies = metadata.get('dependencies')
            if not dependencies:
                return []

            with self.app.app_context():
                plugins_by_name = {
                    plugin.name: plugin for plugin in Plugin.query.all()
                }

            return self._missing_dependencies(dependencies, plugins_by_name)

        except Exception:
            return []

    def _update_plugin_fields(self, plugin: Plugin, plugin_info: Dict) -> None:
        """
        Met à jour les champs d'un plugin existant.
        
        Args:
            plugin (Plugin): Instance du plugin à mettre à jour
            plugin_info (Dict): Nouvelles informations
        """
        plugin.version = plugin_info['version']
        plugin.plugin_api_version = plugin_info.get('plugin_api_version', '2.0')
        plugin.description = plugin_info.get('description', '')
        plugin.author = plugin_info.get('author', '')
        plugin.plugin_type = plugin_info['plugin_type']
        plugin.source = plugin_info['source']
        plugin.path = plugin_info['path']
        plugin.entry_point = plugin_info['entry_point']
        plugin.categories = plugin_info.get('categories', [])
        plugin.input_types = plugin_info.get('input_types', {})
        plugin.heavy_cpu = plugin_info.get('heavy_cpu', False)
        plugin.needs_network = plugin_info.get('needs_network', False)
        plugin.needs_filesystem = plugin_info.get('needs_filesystem', False)
        plugin.metadata_json = json.dumps(plugin_info)

    def _upsert_plugin_record(
        self,
        plugin_info: Dict,
        existing_plugins_by_name: Dict[str, Plugin]
    ) -> bool:
        existing = existing_plugins_by_name.get(plugin_info['name'])

        if existing:
            current_hash = plugin_info.get('_hash', '')
            existing_metadata = {}
            if existing.metadata_json:
                try:
                    existing_metadata = json.loads(existing.metadata_json)
                except json.JSONDecodeError:
                    pass

            existing_hash = existing_metadata.get('_hash', '')
            path_changed = existing.path != plugin_info['path']
            if (
                current_hash and current_hash == existing_hash
                and not path_changed
                and existing.source == plugin_info['source']
            ):
                logger.debug(
                    f"Plugin {plugin_info['name']} inchangé (hash identique)"
                )
                return False

            if path_changed:
                logger.info(
                    f"Plugin {plugin_info['name']} déplacé: "
                    f"{existing.path} -> {plugin_info['path']}"
                )

            # Le plugin.json a changé : décharger le wrapper (métadonnées
            # potentiellement obsolètes) ; il sera rechargé au prochain
            # get_plugin. No-op si le plugin n'est pas chargé.
            self.unload_plugin(plugin_info['name'])

            logger.info(
                f"Mise à jour plugin {plugin_info['name']} "
                f"v{existing.version} -> v{plugin_info['version']}"
            )
            self._update_plugin_fields(existing, plugin_info)
            return True

        logger.info(f"Création nouveau plugin: {plugin_info['name']}")

        new_plugin = Plugin(
            name=plugin_info['name'],
            version=plugin_info['version'],
            plugin_api_version=plugin_info.get('plugin_api_version', '2.0'),
            description=plugin_info.get('description', ''),
            author=plugin_info.get('author', ''),
            plugin_type=plugin_info['plugin_type'],
            source=plugin_info['source'],
            path=plugin_info['path'],
            entry_point=plugin_info['entry_point'],
            categories=plugin_info.get('categories', []),
            input_types=plugin_info.get('input_types', {}),
            heavy_cpu=plugin_info.get('heavy_cpu', False),
            needs_network=plugin_info.get('needs_network', False),
            needs_filesystem=plugin_info.get('needs_filesystem', False),
            enabled=True,
            metadata_json=json.dumps(plugin_info)
        )

        db.session.add(new_plugin)
        existing_plugins_by_name[new_plugin.name] = new_plugin
        return True

    def _cleanup_deleted_plugins_batched(
        self,
        discovered_paths: set,
        existing_plugins_by_name: Dict[str, Plugin]
    ) -> bool:
        deleted_count = 0

        for plugin_name, plugin in list(existing_plugins_by_name.items()):
            if plugin.path in discovered_paths:
                continue

            logger.info(
                f"Suppression plugin {plugin.name} (dossier introuvable: {plugin.path})"
            )
            db.session.delete(plugin)
            existing_plugins_by_name.pop(plugin_name, None)
            deleted_count += 1

        if deleted_count > 0:
            logger.info(f"{deleted_count} plugin(s) supprimé(s) de la DB")
            return True

        return False
    
    # =========================================================================
    # Chargement du schéma
    # =========================================================================
    
    def _load_schema(self) -> None:
        """
        Charge le schéma JSON de validation depuis le fichier plugin.schema.json.
        """
        try:
            schema_path = (
                Path(__file__).parent / 'schemas' / 'plugin.schema.json'
            )
            
            if not schema_path.exists():
                logger.warning(
                    f"Schéma de validation non trouvé: {schema_path}"
                )
                return
            
            with open(schema_path, 'r', encoding='utf-8') as f:
                self._schema = json.load(f)
            
            logger.debug("Schéma de validation chargé avec succès")
            
        except Exception as e:
            logger.error(f"Erreur lors du chargement du schéma: {e}")
            self._schema = None
    
    # =========================================================================
    # Utilitaires
    # =========================================================================
    
    def get_plugin_info(self, plugin_name: str) -> Optional[Dict]:
        """
        Récupère les informations d'un plugin depuis la base de données.
        
        Args:
            plugin_name (str): Nom du plugin
            
        Returns:
            Optional[Dict]: Informations du plugin ou None si non trouvé
        """
        if not self.app:
            return None

        # Cache hit : renvoyer une copie défensive (les appelants peuvent lire
        # librement sans risquer de corrompre l'entrée mise en cache).
        with self._metadata_cache_lock:
            if plugin_name in self._metadata_cache:
                cached = self._metadata_cache[plugin_name]
                return copy.deepcopy(cached) if cached is not None else None

        # Cache miss : charger depuis la DB (hors verrou pour ne pas le tenir
        # pendant l'I/O). get_plugin_info n'est pas appelé de façon concurrente
        # pour un même plugin, donc pas de thundering herd notable.
        info: Optional[Dict] = None
        try:
            with self.app.app_context():
                plugin = Plugin.query.filter_by(name=plugin_name).first()
                if plugin:
                    info = plugin.to_dict(include_metadata=True)
                else:
                    logger.warning(f"Plugin {plugin_name} non trouvé en DB")
        except Exception as e:
            logger.error(f"Erreur récupération plugin {plugin_name}: {e}")
            return None

        with self._metadata_cache_lock:
            self._metadata_cache[plugin_name] = info

        return copy.deepcopy(info) if info is not None else None

    def _invalidate_metadata_cache(self, plugin_name: Optional[str] = None) -> None:
        """Vide le cache de métadonnées (tout, ou un plugin précis)."""
        with self._metadata_cache_lock:
            if plugin_name is None:
                self._metadata_cache.clear()
            else:
                self._metadata_cache.pop(plugin_name, None)
    
    def list_plugins(
        self,
        source: Optional[str] = None,
        category: Optional[str] = None,
        enabled_only: bool = True,
        include_metadata: bool = False
    ) -> List[Dict]:
        """
        Liste les plugins disponibles avec filtres optionnels.

        Args:
            source (str, optional): Filtrer par source ('official', 'custom')
            category (str, optional): Filtrer par catégorie
            enabled_only (bool): Ne retourner que les plugins activés
            include_metadata (bool): Inclure metadata/input_schema/output_types

        Returns:
            List[Dict]: Liste des plugins correspondant aux critères
        """
        if not self.app:
            return []
        
        try:
            with self.app.app_context():
                query = Plugin.query
                
                if source:
                    query = query.filter_by(source=source)
                
                if enabled_only:
                    query = query.filter_by(enabled=True)
                
                plugins = query.all()
                
                # Filtrer par catégorie si spécifié
                if category:
                    plugins = [
                        p for p in plugins
                        if category in (p.categories or [])
                    ]
                
                return [p.to_dict(include_metadata=include_metadata) for p in plugins]
                
        except Exception as e:
            logger.error(f"Erreur listage plugins: {e}")
            return []
    
    def get_discovery_errors(self) -> Dict[str, str]:
        """
        Retourne les erreurs de découverte de plugins.
        
        Returns:
            Dict[str, str]: Dictionnaire {path: error_message}
        """
        return self._loading_errors.copy()
    
    def clear_errors(self) -> None:
        """Efface les erreurs de chargement."""
        self._loading_errors.clear()
    
    # =========================================================================
    # Chargement et exécution de plugins
    # =========================================================================
    
    def get_plugin(
        self,
        plugin_name: str,
        force_reload: bool = False
    ) -> Optional[PluginInterface]:
        """
        Récupère un plugin par son nom, le charge si nécessaire (lazy loading).
        
        Args:
            plugin_name (str): Nom du plugin
            force_reload (bool): Force le rechargement même si déjà chargé
            
        Returns:
            Optional[PluginInterface]: Instance du wrapper du plugin ou None si erreur
        """
        # Plugin édité pendant l'exécution (officiel ou custom) : forcer le
        # rechargement pour prendre en compte le nouveau code.
        if not force_reload and self._is_source_stale(plugin_name):
            logger.info(f"Source du plugin {plugin_name} modifiée, rechargement automatique")
            force_reload = True

        # Fast-path : déjà chargé et pas de force_reload (lecture de dict atomique en CPython)
        if not force_reload and plugin_name in self.loaded_plugins:
            logger.debug(f"Plugin {plugin_name} récupéré du cache")
            return self.loaded_plugins[plugin_name]

        if not self.app:
            logger.error("Pas d'app Flask, impossible de charger le plugin")
            return None

        # Sérialiser le chargement de CE plugin : deux threads concurrents ne
        # doivent pas l'initialiser deux fois (import dynamique + wrapper).
        load_lock = self._get_load_lock(plugin_name)
        with load_lock:
            # Double-check après acquisition : un autre thread a pu le charger
            # pendant qu'on attendait le verrou.
            if not force_reload and plugin_name in self.loaded_plugins:
                logger.debug(f"Plugin {plugin_name} récupéré du cache (post-lock)")
                return self.loaded_plugins[plugin_name]

            return self._load_plugin_locked(plugin_name, force_reload)

    def _get_load_lock(self, plugin_name: str) -> threading.Lock:
        """Retourne (en le créant si besoin) le verrou de chargement d'un plugin."""
        with self._load_lock_guard:
            lock = self._plugin_load_locks.get(plugin_name)
            if lock is None:
                lock = threading.Lock()
                self._plugin_load_locks[plugin_name] = lock
            return lock

    def _is_source_stale(self, plugin_name: str) -> bool:
        """Indique si les sources d'un plugin suivi ont changé depuis son
        chargement (signature du dossier différente). Retourne False pour
        les plugins non suivis (non chargés ou point d'entrée introuvable)."""
        watch = self._watched_sources.get(plugin_name)
        if not watch:
            return False
        plugin_dir, signature = watch
        try:
            return self._source_signature(plugin_dir) != signature
        except OSError:
            return False

    def _source_signature(self, plugin_dir: str) -> Tuple[int, float]:
        """Signature (nombre, mtime max) des fichiers .py d'un dossier de
        plugin, récursivement (hors __pycache__)."""
        count = 0
        max_mtime = 0.0
        for root, dirs, files in os.walk(plugin_dir):
            dirs[:] = [d for d in dirs if d != '__pycache__']
            for filename in files:
                if not filename.endswith('.py'):
                    continue
                try:
                    mtime = os.path.getmtime(os.path.join(root, filename))
                except OSError:
                    continue
                count += 1
                if mtime > max_mtime:
                    max_mtime = mtime
        return count, max_mtime

    def _track_source(self, plugin_name: str, plugin_record: Plugin) -> None:
        """Mémorise la signature des sources du dossier d'un plugin chargé
        (hot-reload).

        Tous les plugins sont suivis (officiels comme customs) : toute édition
        ou ajout de .py dans le dossier déclenche un rechargement automatique
        au prochain get_plugin.
        """
        try:
            entry_file = os.path.join(plugin_record.path, plugin_record.entry_point)
            os.path.getmtime(entry_file)
            self._watched_sources[plugin_name] = (
                plugin_record.path,
                self._source_signature(plugin_record.path),
            )
        except (OSError, TypeError):
            self._watched_sources.pop(plugin_name, None)

    def _load_plugin_locked(
        self,
        plugin_name: str,
        force_reload: bool
    ) -> Optional[PluginInterface]:
        """Charge et instancie un plugin. À appeler sous le verrou du plugin."""
        try:
            with self.app.app_context():
                # Récupérer les informations du plugin depuis la DB
                plugin_record = Plugin.query.filter_by(name=plugin_name).first()
                
                if not plugin_record:
                    logger.error(f"Plugin {plugin_name} non trouvé en DB")
                    return None
                
                if not plugin_record.enabled:
                    logger.warning(f"Plugin {plugin_name} est désactivé")
                    return None
                
                # Créer les métadonnées
                metadata = PluginMetadata(
                    name=plugin_record.name,
                    version=plugin_record.version,
                    plugin_type=PluginType(plugin_record.plugin_type),
                    entry_point=plugin_record.entry_point,
                    path=plugin_record.path,
                    timeout_seconds=self._get_timeout_from_metadata(plugin_record),
                    heavy_cpu=bool(getattr(plugin_record, 'heavy_cpu', False)),
                    needs_network=bool(getattr(plugin_record, 'needs_network', False)),
                )
                
                # Créer le wrapper approprié
                wrapper = create_plugin_wrapper(
                    plugin_record.plugin_type,
                    metadata,
                    plugin_manager=self
                )
                
                if not wrapper:
                    logger.error(
                        f"Impossible de créer wrapper pour {plugin_name} "
                        f"(type: {plugin_record.plugin_type})"
                    )
                    return None
                
                # Initialiser le plugin
                if not wrapper.initialize():
                    logger.error(f"Échec d'initialisation du plugin {plugin_name}")
                    self._loading_errors[plugin_name] = "Échec d'initialisation"
                    return None
                
                # Mettre en cache
                self.loaded_plugins[plugin_name] = wrapper

                # Suivre la source du plugin pour le hot-reload (toute source)
                self._track_source(plugin_name, plugin_record)

                # Effacer l'erreur si elle existait
                self._loading_errors.pop(plugin_name, None)

                logger.info(f"Plugin {plugin_name} chargé avec succès")

                return wrapper
                
        except Exception as e:
            logger.opt(exception=e).error(
                "Erreur lors du chargement du plugin {}: {}",
                plugin_name,
                e,
            )
            self._loading_errors[plugin_name] = str(e)
            return None

    @contextmanager
    def _execution_slot(self, metadata: Dict[str, Any]):
        """
        Borne le nombre de plugins exécutés simultanément
        (préférence ``geoApp.plugins.executor.maxParallelRuns``).

        Deux cas ne consomment pas de slot :

        - les appels imbriqués (``plugin_execution_depth`` > 0 : un plugin
          qui en exécute un autre — le slot du parent est déjà tenu, en
          acquérir un second bloquerait dès que la limite est atteinte) ;
        - les plugins ``kinds: meta`` (orchestrateurs qui bornent eux-mêmes
          leurs enfants — exécutés en parallèle dans leurs propres threads,
          chacun acquérant son propre slot).
        """
        depth = plugin_execution_depth.get()
        kinds = metadata.get('kinds') or []
        is_meta = isinstance(kinds, list) and 'meta' in kinds
        acquire = depth == 0 and not is_meta

        if acquire:
            with self._exec_cond:
                while self._exec_running >= self.max_parallel_runs:
                    self._exec_cond.wait()
                self._exec_running += 1

        token = plugin_execution_depth.set(depth + 1)
        try:
            yield
        finally:
            plugin_execution_depth.reset(token)
            if acquire:
                with self._exec_cond:
                    self._exec_running -= 1
                    self._exec_cond.notify()

    def execute_plugin(
        self,
        plugin_name: str,
        inputs: Dict[str, Any],
        *,
        apply_scoring: bool = False,
        validate_inputs: bool = False
    ) -> Dict[str, Any]:
        """
        Exécute un plugin avec les inputs fournis.

        Passe par la couche centrale d'exécution (plugins/executor.py) :
        - normalisation des inputs selon le bloc ``text_handling`` du
          plugin.json (``apply_text_handling``),
        - normalisation du résultat vers le contrat documenté
          (``normalize_plugin_result``, mapping legacy 'success' -> 'ok'),
        - scoring post-exécution optionnel via ``apply_scoring`` (opt-in :
          le metasolver conserve son propre scoring et ne l'active pas).

        Args:
            plugin_name (str): Nom du plugin à exécuter
            inputs (dict): Paramètres d'entrée pour le plugin
            apply_scoring (bool): Appliquer le scoring post-exécution
            validate_inputs (bool): Valider les inputs contre le bloc
                ``input_types`` du plugin.json avant exécution. Opt-in :
                activé uniquement par la route HTTP /execute — les
                orchestrateurs internes (metasolver, workflow, batch, tasks)
                envoient des inputs volontairement partiels.

        Returns:
            Dict: Résultat de l'exécution au format standardisé
        """
        # Récupérer le plugin (lazy loading)
        plugin = self.get_plugin(plugin_name)

        if not plugin:
            # Un plugin existant mais désactivé remonte une erreur dédiée.
            info = self.get_plugin_info(plugin_name)
            if info and info.get('enabled') is False:
                logger.error(f"Plugin {plugin_name} désactivé")
                return normalize_plugin_result({
                    "status": "error",
                    "summary": f"Plugin {plugin_name} désactivé",
                    "results": [],
                    "plugin_info": {
                        "name": plugin_name,
                        "version": info.get('version', 'unknown'),
                        "execution_time_ms": 0
                    },
                    "error": {
                        "type": "PluginDisabled",
                        "code": "plugin_disabled",
                        "message": f"Plugin {plugin_name} désactivé"
                    }
                }, name=plugin_name, version=info.get('version', 'unknown'))

            logger.error(f"Plugin {plugin_name} non disponible pour exécution")
            return normalize_plugin_result({
                "status": "error",
                "summary": f"Plugin {plugin_name} non disponible",
                "results": [],
                "plugin_info": {
                    "name": plugin_name,
                    "version": "unknown",
                    "execution_time_ms": 0
                },
                "error": {
                    "type": "PluginUnavailable",
                    "code": "plugin_unavailable",
                    "message": f"Plugin {plugin_name} non disponible"
                }
            }, name=plugin_name, version='unknown')

        # Métadonnées du plugin.json (text_handling, input_types, version).
        # Si elles sont indisponibles (pas d'app Flask, erreur DB), on
        # continue simplement sans normalisation des inputs.
        info: Dict[str, Any] = {}
        try:
            fetched_info = self.get_plugin_info(plugin_name)
            if isinstance(fetched_info, dict):
                info = fetched_info
        except Exception as e:
            logger.warning(
                f"Métadonnées indisponibles pour {plugin_name}, "
                f"normalisation des inputs ignorée: {e}"
            )

        metadata = info.get('metadata')
        metadata = metadata if isinstance(metadata, dict) else {}
        text_handling = metadata.get('text_handling')
        input_types = metadata.get('input_types') or info.get('input_types')
        plugin_version = info.get('version') or 'unknown'

        # Validation serveur des inputs (opt-in : uniquement la route
        # /execute — les orchestrateurs internes envoient des inputs partiels).
        if validate_inputs:
            try:
                input_errors = validate_plugin_inputs(inputs, input_types)
            except Exception as e:
                # Un crash du validateur ne doit jamais bloquer l'exécution
                logger.warning(
                    f"Validation des inputs de {plugin_name} impossible, "
                    f"exécution poursuivie: {e}"
                )
            else:
                if input_errors:
                    message = "Paramètres invalides — " + "; ".join(
                        f"{field}: {msg}"
                        for field, msg in input_errors.items()
                    )
                    logger.warning(f"Inputs rejetés pour {plugin_name}: {message}")
                    return {
                        "status": "error",
                        "summary": message,
                        "results": [],
                        "plugin_info": {
                            "name": plugin_name,
                            "version": plugin_version,
                            "execution_time_ms": 0
                        },
                        "error": {
                            "type": "InputValidationError",
                            "code": "invalid_inputs",
                            "message": message,
                            "fields": input_errors
                        }
                    }

        # Normalisation des inputs (portage de normalizeInputsForPlugin)
        warnings: List[str] = []
        try:
            inputs, warnings = apply_text_handling(
                inputs, text_handling, input_types
            )
        except TextHandlingError as e:
            logger.warning(
                f"Inputs refusés par text_handling pour {plugin_name}: {e}"
            )
            return {
                "status": "error",
                "summary": str(e),
                "results": [],
                "plugin_info": {
                    "name": plugin_name,
                    "version": plugin_version,
                    "execution_time_ms": 0
                },
                "error": {
                    "type": "TextHandlingError",
                    "code": "text_normalization",
                    "message": str(e)
                }
            }
        except Exception as e:
            logger.warning(
                f"Échec normalisation inputs pour {plugin_name}, "
                f"inputs d'origine conservés: {e}"
            )
            warnings = []

        exec_started = time.monotonic()
        try:
            logger.info(f"Exécution du plugin {plugin_name}")

            # Exécuter le plugin (borne maxParallelRuns sur la concurrence)
            with self._execution_slot(metadata):
                raw_result = plugin.execute(inputs)
            exec_elapsed_ms = (time.monotonic() - exec_started) * 1000

            # Normaliser vers le contrat de résultat documenté
            result = normalize_plugin_result(
                raw_result,
                name=plugin_name,
                version=plugin_version,
            )

            # Avertissements de normalisation des inputs (diacritiques,
            # caractères non supportés...) : fusion avec ceux du plugin.
            if warnings:
                existing_warnings = result.get('warnings')
                if isinstance(existing_warnings, list):
                    result['warnings'] = warnings + existing_warnings
                else:
                    result['warnings'] = warnings

            logger.info(
                f"Plugin {plugin_name} exécuté avec succès "
                f"(status: {result.get('status')})"
            )

            if apply_scoring:
                try:
                    result = score_plugin_results(
                        result,
                        inputs,
                        context=scoring_context_from_inputs(inputs),
                    )
                except Exception as e:
                    logger.warning(
                        f"Scoring integration error for {plugin_name}: {e}"
                    )

            self._append_missing_dependency_warning(result, plugin_name)

            self._record_plugin_usage(
                plugin_name,
                ok=result.get('status') != 'error',
                elapsed_ms=exec_elapsed_ms,
            )

            return result

        except Exception as e:
            logger.opt(exception=e).error(
                "Erreur lors de l'exécution du plugin {}: {}",
                plugin_name,
                e,
            )
            result = {
                "status": "error",
                "summary": f"Erreur d'exécution: {str(e)}",
                "results": [],
                "plugin_info": {
                    "name": plugin_name,
                    "version": "unknown",
                    "execution_time_ms": 0
                },
                "error": {
                    "type": type(e).__name__,
                    "message": str(e)
                }
            }
            self._append_missing_dependency_warning(result, plugin_name)
            self._record_plugin_usage(
                plugin_name,
                ok=False,
                elapsed_ms=(time.monotonic() - exec_started) * 1000,
            )
            return result

    def _record_plugin_usage(
        self, plugin_name: str, ok: bool, elapsed_ms: float
    ) -> None:
        """
        Enregistre une exécution dans les statistiques d'usage
        (``plugin_usage_stats``). Toutes les sources sont comptées, y
        compris les exécutions imbriquées (enfants du metasolver). Un
        échec d'écriture ne doit jamais casser l'exécution.
        """
        if not self.app:
            return
        try:
            with self.app.app_context():
                stat = db.session.get(PluginUsageStat, plugin_name)
                if stat is None:
                    stat = PluginUsageStat(name=plugin_name)
                    db.session.add(stat)
                stat.record_execution(ok, elapsed_ms)
                db.session.commit()
        except Exception as e:
            logger.warning(
                f"Statistiques d'usage non enregistrées pour {plugin_name}: {e}"
            )

    def _append_missing_dependency_warning(
        self,
        result: Dict[str, Any],
        plugin_name: str
    ) -> None:
        """Ajoute un avertissement "Dépendances manquantes" à un résultat en
        erreur (indice fort que l'échec vient d'une dep absente — jamais
        bloquant, simple indice pour l'utilisateur)."""
        if result.get('status') != 'error':
            return

        missing = self._missing_dependencies_for(plugin_name)
        if not missing:
            return

        warnings = result.get('warnings')
        if not isinstance(warnings, list):
            warnings = []
        warnings.append(f"Dépendances manquantes: {', '.join(missing)}")
        result['warnings'] = warnings
    
    def unload_plugin(self, plugin_name: str) -> bool:
        """
        Décharge un plugin de la mémoire.
        
        Args:
            plugin_name (str): Nom du plugin à décharger
            
        Returns:
            bool: True si le déchargement a réussi
        """
        if plugin_name not in self.loaded_plugins:
            logger.debug(f"Plugin {plugin_name} n'est pas chargé")
            return True

        # Même verrou que le chargement : un unload ne doit pas courir avec une
        # (ré)initialisation en cours du même plugin.
        load_lock = self._get_load_lock(plugin_name)
        with load_lock:
            plugin = self.loaded_plugins.get(plugin_name)
            if plugin is None:
                return True
            try:
                plugin.cleanup()
                del self.loaded_plugins[plugin_name]
                self._watched_sources.pop(plugin_name, None)

                logger.info(f"Plugin {plugin_name} déchargé")

                return True

            except Exception as e:
                logger.error(f"Erreur lors du déchargement du plugin {plugin_name}: {e}")
                return False
    
    def unload_all_plugins(self) -> None:
        """Décharge tous les plugins chargés."""
        plugin_names = list(self.loaded_plugins.keys())
        
        for plugin_name in plugin_names:
            self.unload_plugin(plugin_name)
        
        logger.info(f"{len(plugin_names)} plugin(s) déchargé(s)")

    def preload_enabled_plugins(self) -> int:
        """
        Précharge les plugins actifs lorsque le lazy mode est désactivé.
        """
        if not self.app:
            return 0

        count = 0
        try:
            with self.app.app_context():
                plugin_names = [
                    plugin.name
                    for plugin in Plugin.query.filter_by(enabled=True).all()
                ]

            for plugin_name in plugin_names:
                if self.get_plugin(plugin_name):
                    count += 1

            logger.info("Préchargement de {} plugin(s)", count)
        except Exception as error:
            logger.error("Erreur lors du préchargement des plugins: {}", error)

        return count
    
    def set_plugin_enabled(self, plugin_name: str, enabled: bool) -> Optional[Dict]:
        """
        Active ou désactive un plugin en DB. Un plugin désactivé est
        déchargé et refusé par get_plugin jusqu'à réactivation.

        Args:
            plugin_name (str): Nom du plugin
            enabled (bool): Nouvel état

        Returns:
            Optional[Dict]: Représentation du plugin, None si introuvable
        """
        if not self.app:
            return None

        try:
            with self.app.app_context():
                plugin = Plugin.query.filter_by(name=plugin_name).first()
                if plugin is None:
                    logger.warning(f"Plugin {plugin_name} non trouvé en DB")
                    return None

                plugin.enabled = bool(enabled)
                db.session.commit()

                if not enabled:
                    self.unload_plugin(plugin_name)

                self._invalidate_metadata_cache(plugin_name)

                logger.info(
                    f"Plugin {plugin_name} {'activé' if enabled else 'désactivé'}"
                )

                return plugin.to_dict()

        except Exception as e:
            db.session.rollback()
            logger.opt(exception=e).error(
                "Erreur lors du changement d'état du plugin {}: {}",
                plugin_name,
                e,
            )
            raise

    def reload_plugin(self, plugin_name: str) -> bool:
        """
        Recharge un plugin (décharge puis recharge).
        
        Args:
            plugin_name (str): Nom du plugin à recharger
            
        Returns:
            bool: True si le rechargement a réussi
        """
        logger.info(f"Rechargement du plugin {plugin_name}")

        # Décharger
        self.unload_plugin(plugin_name)

        # Invalider le cache de métadonnées (le plugin.json a pu changer)
        self._invalidate_metadata_cache(plugin_name)

        # Recharger
        plugin = self.get_plugin(plugin_name, force_reload=True)

        return plugin is not None

    def reload_all_plugins(self) -> int:
        """
        Recharge tous les plugins actuellement chargés en mémoire.
        
        Returns:
            int: Nombre de plugins rechargés avec succès
        """
        plugin_names = list(self.loaded_plugins.keys())
        success_count = 0
        
        logger.info(f"Début du rechargement de {len(plugin_names)} plugins")
        
        for name in plugin_names:
            if self.reload_plugin(name):
                success_count += 1
                
        logger.info(f"Rechargement terminé: {success_count}/{len(plugin_names)} plugins rechargés")
        return success_count
    
    def _get_timeout_from_metadata(self, plugin_record: Plugin) -> int:
        """
        Extrait le timeout du metadata_json du plugin.
        
        Args:
            plugin_record (Plugin): Enregistrement du plugin
            
        Returns:
            int: Timeout en secondes (défaut: 30)
        """
        default_timeout = getattr(self, 'default_timeout', 60)
        allow_long_running = getattr(self, 'allow_long_running', False)
        try:
            if plugin_record.metadata_json:
                metadata = json.loads(plugin_record.metadata_json)

                # Les plugins meta orchestrent d'autres plugins in-process et bornent
                # eux-mêmes chaque enfant (qui reçoit son propre timeout dur). Leur
                # imposer un mur wall-clock tuerait tout le sous-arbre de threads :
                # timeout 0 => pas de watchdog au niveau du wrapper.
                kinds = metadata.get('kinds') or []
                if isinstance(kinds, list) and 'meta' in kinds:
                    return 0

                timeout = metadata.get('timeout_seconds', default_timeout)
                if not allow_long_running:
                    return min(timeout, default_timeout)
                return timeout
        except Exception:
            pass

        return default_timeout
    
    # =========================================================================
    # Gestion du statut
    # =========================================================================
    
    def get_plugin_status(self) -> Dict[str, Dict]:
        """
        Retourne l'état actuel de tous les plugins.
        
        Returns:
            Dict[str, Dict]: État de chaque plugin {name: {enabled, loaded, error}}
        """
        if not self.app:
            return {}
        
        status = {}
        
        try:
            with self.app.app_context():
                all_plugins = Plugin.query.all()
                plugins_by_name = {p.name: p for p in all_plugins}
                stats_by_name = {
                    s.name: s for s in PluginUsageStat.query.all()
                }

                for plugin in all_plugins:
                    dependencies = []
                    if plugin.metadata_json:
                        try:
                            dependencies = (
                                json.loads(plugin.metadata_json).get('dependencies')
                                or []
                            )
                        except (json.JSONDecodeError, TypeError):
                            dependencies = []

                    status[plugin.name] = {
                        "enabled": plugin.enabled,
                        "loaded": plugin.name in self.loaded_plugins,
                        "error": (
                            self._loading_errors.get(plugin.name)
                            or self._loading_errors.get(plugin.path)
                        ),
                        "version": plugin.version,
                        "source": plugin.source,
                        "plugin_type": plugin.plugin_type,
                        "missing_dependencies": self._missing_dependencies(
                            dependencies, plugins_by_name
                        ),
                        "usage": (
                            stats_by_name[plugin.name].to_dict()
                            if plugin.name in stats_by_name else None
                        )
                    }
        except Exception as e:
            logger.error(f"Erreur lors de la récupération du statut: {e}")
        
        return status

    def get_orphan_discovery_errors(self) -> Dict[str, str]:
        """
        Retourne les erreurs de découverte des dossiers de plugins non
        enregistrés en DB (clés = chemins de dossiers).

        Returns:
            Dict[str, str]: {chemin_du_dossier: message_d_erreur}
        """
        if not self.app:
            return {}

        try:
            with self.app.app_context():
                known_keys = set()
                for plugin in Plugin.query.all():
                    known_keys.add(plugin.name)
                    if plugin.path:
                        known_keys.add(plugin.path)
        except Exception as e:
            logger.error(f"Erreur lors de la récupération des erreurs orphelines: {e}")
            return {}

        return {
            key: error
            for key, error in self._loading_errors.items()
            if key not in known_keys
        }
    
    def __repr__(self):
        return (
            f"<PluginManager plugins_dir={self.plugins_dir} "
            f"loaded={len(self.loaded_plugins)}>"
        )

    def _load_runtime_preferences(self) -> None:
        if not self.app:
            return

        try:
            with self.app.app_context():
                self.lazy_mode = bool(get_value_or_default('geoApp.plugins.lazyMode', True))
                self.default_timeout = int(get_value_or_default('geoApp.plugins.executor.timeoutSec', 60))
                self.allow_long_running = bool(get_value_or_default('geoApp.plugins.executor.allowLongRunning', False))
                max_parallel = get_value_or_default(
                    'geoApp.plugins.executor.maxParallelRuns', 2
                )
                with self._exec_cond:
                    self.max_parallel_runs = max(1, int(max_parallel or 2))
                    # Une limite relevée doit réveiller les exécutions en
                    # attente d'un slot.
                    self._exec_cond.notify_all()
                logger.info(
                    "Préférences plugins -> lazy_mode={} timeout={}s "
                    "allow_long_running={} max_parallel_runs={}",
                    self.lazy_mode,
                    self.default_timeout,
                    self.allow_long_running,
                    self.max_parallel_runs,
                )
        except Exception as error:
            logger.warning("Impossible de charger les préférences plugins: {}", error)

    def refresh_runtime_preferences(self) -> None:
        """
        Recharge les préférences runtime (lazy mode, timeout par défaut,
        allow_long_running, max_parallel_runs) et réapplique le nouveau
        timeout sur les wrappers déjà chargés (le lazy mode ne sert qu'au
        préchargement de démarrage : rien n'est préchargé ni déchargé ici).
        """
        if not self.app:
            return

        old_timeout = self.default_timeout
        old_allow_long_running = self.allow_long_running
        self._load_runtime_preferences()

        if (
            (self.default_timeout, self.allow_long_running)
            == (old_timeout, old_allow_long_running)
            or not self.loaded_plugins
        ):
            return

        try:
            with self.app.app_context():
                records = {
                    plugin.name: plugin
                    for plugin in Plugin.query.filter(
                        Plugin.name.in_(list(self.loaded_plugins.keys()))
                    ).all()
                }

                updated = 0
                for name, wrapper in list(self.loaded_plugins.items()):
                    record = records.get(name)
                    if record is None or not hasattr(wrapper, 'metadata'):
                        continue
                    wrapper.metadata.timeout_seconds = (
                        self._get_timeout_from_metadata(record)
                    )
                    updated += 1

            logger.info(
                "Timeout réappliqué sur {} plugin(s) chargé(s)", updated
            )
        except Exception as error:
            logger.warning(
                "Impossible de réappliquer les timeouts plugins: {}", error
            )
