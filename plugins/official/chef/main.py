"""Chef : programmes écrits comme des recettes de cuisine (David Morgan-Mar, 2002).

Spécification : dangermouse.net/esoteric/chef.html. Sémantique alignée sur GC Wizard, dont les
recettes de géocaches et les tests servent de référence (y compris ses recettes en allemand,
reprises de kryptografie.de) :

- ingrédients : « [valeur] [heaped|level] [mesure] nom » ; g, kg, pinch = sec ; ml, l, dash,
  drop = liquide ; cup, teaspoon, tablespoon = indéterminé (affiché comme un nombre) ; sans valeur,
  l'ingrédient vaut 0 ;
- « Add / Remove / Combine / Divide » modifient la valeur au sommet du bol (division entière) ;
- « Liquefy contents of the mixing bowl » liquéfie aussi le plat de même rang ;
- « Serves n » affiche les n premiers plats, du sommet vers le fond, les nombres collés ;
- boucles « Verb the ingredient. … Verb [the ingredient] until verbed. » (shake/shaken,
  stir/stirred, carry/carried…), « Set aside », sous-recettes « Serve with », « Refrigerate » ;
- une sous-recette travaille sur des copies des bols et des plats et ne sert rien elle-même
  (seul son premier bol revient au chef). GC Wizard copie les bols en surface : la sous-recette y
  modifie aussi les ingrédients du chef, ce que la spécification exclut ; on ne le reproduit pas.

Le texte est d'abord normalisé comme le fait GC Wizard : minuscules, umlauts (ä -> ae…), un point
au bout de chaque ligne, titre « nouvelle cuisine » ajouté s'il manque, lignes vides tolérées
dans les ingrédients et la méthode.
"""

from __future__ import annotations

import random
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase

MAX_STEPS = 2_000_000
MAX_DEPTH = 50
NAME = r"[a-z0-9 \-'àâçéèêëîïôûùÿ]+"
ORD = r"(\d+)(?:st|nd|rd|th)"

ENGLISH = [
    ("take", re.compile(rf"^take(?: the)? ({NAME}) from(?: the)? refrigerator$")),
    ("putfold", re.compile(rf"^(put|fold)(?: the)? ({NAME}) into(?: the)?(?: {ORD})? mixing bowl$")),
    ("adddry", re.compile(rf"^add(?: the)? dry ingredients(?: to(?: the)?(?: {ORD})? mixing bowl)?$")),
    ("arith", re.compile(rf"^(add|remove|combine|divide)(?: the)? ({NAME}?)(?: (?:to|into|from)(?: the)?(?: {ORD})? mixing bowl)?$")),
    ("liquefybowl", re.compile(rf"^liqu[ie]fy(?: the)? contents of(?: the)?(?: {ORD})? mixing bowl$")),
    ("liquefy", re.compile(rf"^liqu[ie]fy(?: the)? ({NAME})$")),
    ("stir", re.compile(rf"^stir(?: (?:the )?(?:{ORD} )?mixing bowl)? for (\d+) minutes?$")),
    ("stirinto", re.compile(rf"^stir(?: the)? ({NAME}) into(?: the)?(?: {ORD})? mixing bowl$")),
    ("mix", re.compile(rf"^mix(?: (?:the )?(?:{ORD} )?mixing bowl)?(?: well)?$")),
    ("clean", re.compile(rf"^clean(?: the)?(?: {ORD})? mixing bowl(?: well)?$")),
    ("pour", re.compile(rf"^pour(?: the)? contents of(?: the)?(?: {ORD})? mixing bowl into(?: the)?(?: {ORD})? baking dish$")),
    ("setaside", re.compile(r"^set aside$")),
    ("refrigerate", re.compile(r"^refrigerate(?: for (\d+) hours?)?$")),
    ("serve", re.compile(rf"^serve with(?: the)? ({NAME})$")),
    ("remember", re.compile(r"^suggestion: .*$")),
    ("until", re.compile(rf"^([a-z0-9]+)(?: (?:the )?({NAME}))? until ([a-z0-9]+)$")),
    ("verb", re.compile(rf"^([a-z0-9]+)(?: the)? ({NAME})$")),
]

GERMAN = [
    ("take", re.compile(rf"^(?:den |die |das )?({NAME}) aus (?:dem )?kuehlschrank nehmen$")),
    ("put", re.compile(rf"^(?:den |die |das )?({NAME}) in(?: die)?(?: (\d+)te)? (?:ruehr)?schuessel geben$")),
    ("fold", re.compile(rf"^(?:den |die |das )?({NAME})(?: in(?: die)?(?: (\d+)te)? (?:ruehr)?schuessel)? unterheben$")),
    ("adddry", re.compile(r"^alle festen zutaten(?:(?: (?:zu)?(?:(?: )?de)?(?:r)?)?(?: (\d+)ten)? (?:ruehr)?schuessel)? hinzugeben$")),
    ("arith_de", re.compile(rf"^(?:den |die |das )?({NAME}?)(?: (?:zu |mit |aus |in (?:der |die )?)(?:(\d+)ten? )?(?:ruehr)?schuessel)?(?: )?(dazugeben|hinzufuegen|abschoepfen|entfernen|kombinieren|teilen)$")),
    ("liquefybowl", re.compile(r"^inhalte? der (?:(\d+)ten )?(?:ruehr)?schuessel(?: auf dem stoevchen)?(?: erhitzen| zerlassen| schmelzen| verfluessigen| koecheln)$")),
    ("liquefy", re.compile(rf"^(?:den |die |das )?({NAME})(?: erhitzen| zerlassen| schmelzen| verfluessigen)$")),
    ("stir", re.compile(r"^(?:(?:die )?(?:(\d+)te )?(?:ruehr)?schuessel )?fuer (\d+) minuten? umruehren$")),
    ("stirinto", re.compile(rf"^(?:das |die |den )?({NAME}) (?:in (?:die )?(?:(\d+)te )?(?:ruehr)?schuessel )?unterruehren$")),
    ("mix", re.compile(r"^inhalt der (?:(\d+)ten )?(?:ruehr)?schuessel gut verruehren$")),
    ("clean", re.compile(r"^(?:(\d+)te )?(?:ruehr)?schuessel (?:abwaschen|saeubern)$")),
    ("pour", re.compile(r"^(?:inhalte?(?: der)?(?: (\d+)ten?)? )?(?:ruehr)?schuessel(?: auf| in)(?: die| das| den| eine?n?)?(?: (\d+)ten?)? (?:grossen )?(?:servier(?:schale|platte)|teller|backblech|topf) (?:giessen|stuerzen|schuetten|heben)$")),
    ("setaside", re.compile(r"^(?:zur seite stellen|stelle beiseite)")),
    ("refrigerate", re.compile(r"^(?:einfrieren|gefriere)(?: fuer (\d+) stunden?)?$")),
    ("serve", re.compile(r"^serviere mit (?:dem |einem )?([a-z0-9 ]+)$")),
    ("remember", re.compile(r"^vorschlag: .*$")),
    ("pour_any", re.compile(r"^.*servieren$")),            # cas particulier de kryptografie.de
    ("liquefy_any", re.compile(r"^.*koecheln.*$")),          # idem
    ("until_de", re.compile(rf"^solange ([a-z0-9]+) bis (?:(?:das |den |die )?({NAME}))? zur weiterarbeitung bereit$")),
    ("verb_de", re.compile(r"^(?:das |den |die )?([a-z0-9]+) ([a-z0-9 ]+)$")),
]

DRY_TYPES = {"heaped", "level", "gestrichen", "gehaeuft"}
DRY = re.compile(r"^(?:gr?|kg|pinch(?:es)?|prisen?)$")
LIQUID = re.compile(r"^(?:ml|l|dash(?:es)?|drops?|spritzer|tropfen)$")
EITHER = re.compile(r"^(?:cups?|tassen?|teaspoons?|tablespoons?|teeloeffel|essloeffel)$")
SECTIONS = {
    "ingredients": ("ingredients", "zutaten"),
    "time": ("cooking time", "garzeit"),
    "oven": ("pre-heat oven", "pre heat oven", "ofen auf"),
    "method": ("method", "zubereitung"),
    "serves": ("serves", "portionen"),
}


class ChefError(Exception):
    pass


@dataclass
class Item:
    value: int
    liquid: bool


@dataclass
class Statement:
    op: str
    ingredient: Optional[str] = None
    bowl: int = 0
    dish: int = 0
    number: int = 0
    verb: Optional[str] = None
    aux: Optional[str] = None
    text: str = ""


@dataclass
class Recipe:
    title: str
    ingredients: Dict[str, Item] = field(default_factory=dict)
    method: List[Statement] = field(default_factory=list)
    serves: int = 0


# ─────────────────────────────────────────────────────────────────────────────
# Lecture de la recette
# ─────────────────────────────────────────────────────────────────────────────

def normalize(text: str) -> List[str]:
    text = text.lower().replace("\r\n", "\n").replace("\r", "\n")
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(a, b)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    lines = [line + "." if line and not line.endswith((".", ":")) else line for line in lines]
    return lines


def section_of(line: str) -> Optional[str]:
    for name, prefixes in SECTIONS.items():
        if line.startswith(prefixes):
            return name
    return None


def parse_ingredient(line: str) -> Tuple[str, Item]:
    tokens = line.rstrip(".").split()
    value, liquid = 0, False
    index = 0
    if tokens and re.match(r"^\d+$", tokens[0]):
        value = int(tokens[0])
        index = 1
        if index < len(tokens) and tokens[index] in DRY_TYPES:
            index += 1
        if index < len(tokens):
            if DRY.match(tokens[index]):
                index += 1
            elif LIQUID.match(tokens[index]):
                liquid = True
                index += 1
            elif EITHER.match(tokens[index]):
                index += 1
    name = " ".join(tokens[index:]).strip()
    if not name:
        raise ChefError(f"ingrédient sans nom : « {line} »")
    return name, Item(value, liquid)


def _bowl(group: Optional[str]) -> int:
    return int(group) - 1 if group else 0


def parse_statement(sentence: str, german: bool) -> Statement:
    for op, pattern in (GERMAN if german else ENGLISH):
        match = pattern.match(sentence)
        if not match:
            continue
        g = match.groups()
        if op == "take":
            return Statement("take", g[0], text=sentence)
        if op == "putfold":
            return Statement(g[0], g[1], bowl=_bowl(g[2]), text=sentence)
        if op in ("put", "fold"):
            return Statement(op, g[0], bowl=_bowl(g[1]), text=sentence)
        if op == "adddry":
            return Statement("adddry", bowl=_bowl(g[0]), text=sentence)
        if op == "arith":
            return Statement(g[0], g[1], bowl=_bowl(g[2]), text=sentence)
        if op == "arith_de":
            kind = {"dazugeben": "add", "hinzufuegen": "add", "abschoepfen": "remove", "entfernen": "remove",
                    "kombinieren": "combine", "teilen": "divide"}[g[2]]
            return Statement(kind, g[0], bowl=_bowl(g[1]), text=sentence)
        if op == "liquefybowl":
            return Statement("liquefybowl", bowl=_bowl(g[0]), text=sentence)
        if op == "liquefy":
            return Statement("liquefy", g[0], text=sentence)
        if op == "stir":
            return Statement("stir", bowl=_bowl(g[0]), number=int(g[1]), text=sentence)
        if op == "stirinto":
            return Statement("stirinto", g[0], bowl=_bowl(g[1]), text=sentence)
        if op in ("mix", "clean"):
            return Statement(op, bowl=_bowl(g[0]), text=sentence)
        if op == "pour":
            return Statement("pour", bowl=_bowl(g[0]), dish=_bowl(g[1]), text=sentence)
        if op == "pour_any":
            return Statement("pour", text=sentence)
        if op == "liquefy_any":
            return Statement("liquefybowl", text=sentence)
        if op == "setaside":
            return Statement("setaside", text=sentence)
        if op == "refrigerate":
            return Statement("refrigerate", number=int(g[0]) if g[0] else 0, text=sentence)
        if op == "serve":
            return Statement("serve", aux=g[0].strip(), text=sentence)
        if op == "remember":
            return Statement("noop", text=sentence)
        if op == "until":
            return Statement("until", g[1], verb=g[2], text=sentence)
        if op == "verb":
            return Statement("verb", g[1], verb=g[0], text=sentence)
        if op == "until_de":
            return Statement("until", g[1], verb=g[0], text=sentence)
        if op == "verb_de":
            return Statement("verb", g[0], verb=g[1], text=sentence)
    raise ChefError(f"instruction inconnue : « {sentence} »")


def parse(text: str) -> Tuple[Dict[str, Recipe], Recipe, bool]:
    """Découpe le texte en recettes, ligne par ligne (les lignes vides ne font que séparer).

    Une ligne qui n'est pas un en-tête ouvre une nouvelle recette après « Serves », ou après une
    ligne vide dans la méthode si le prochain en-tête est celui d'une recette (ingrédients, méthode…)
    et non le « Serves » de la recette en cours.
    """
    lines = normalize(text)
    if not lines:
        raise ChefError("recette vide")
    german = any(line.startswith(("zutaten", "zubereitung")) for line in lines)
    if section_of(lines[0]) == "ingredients":
        lines = ["nouvelle cuisine.", ""] + lines

    recipes: Dict[str, Recipe] = {}
    main: Optional[Recipe] = None
    recipe: Optional[Recipe] = None
    state = "start"
    method_lines: List[str] = []

    def next_header(index: int) -> Optional[str]:
        for line in lines[index + 1:]:
            kind = section_of(line)
            if kind:
                return kind
        return None

    def finish_method() -> None:
        if recipe is None or not method_lines:
            return
        joined = " ".join(method_lines)
        joined = re.sub(r"^(?:methods?|zubereitung)\s*[.:]\s*", "", joined)
        if german:
            joined = joined.replace(" und ", ". ")       # « … köcheln lassen und dann servieren »
        for sentence in joined.split("."):
            sentence = sentence.strip(" :")
            if sentence:
                recipe.method.append(parse_statement(sentence, german))
        method_lines.clear()

    after_blank = True
    for index, line in enumerate(lines):
        if not line:
            after_blank = True
            continue
        kind = section_of(line)
        if kind is None:
            new_title = state in ("start", "served") or (
                state == "method" and after_blank and next_header(index) in ("ingredients", "method", "time", "oven"))
            if new_title:
                finish_method()
                title = line.rstrip(".").strip()
                recipe = Recipe(title)
                recipes[title] = recipe
                main = main or recipe
                state = "title"
            elif state == "ingredients":
                name, item = parse_ingredient(line)
                recipe.ingredients[name] = item
            elif state == "method":
                method_lines.append(line)
            # titre suivi de commentaires, temps de cuisson, four : ignorés
        elif recipe is None:
            raise ChefError("titre de recette manquant")
        elif kind == "ingredients":
            state = "ingredients"
        elif kind == "method":
            state = "method"
            method_lines.append(line)
        elif kind == "serves":
            finish_method()
            match = re.search(r"(\d+)", line)
            recipe.serves = int(match.group(1)) if match else 0
            state = "served"
        else:
            finish_method()
            state = kind
        after_blank = False
    finish_method()
    if main is None:
        raise ChefError("aucune recette")
    return recipes, main, german


# ─────────────────────────────────────────────────────────────────────────────
# Cuisine
# ─────────────────────────────────────────────────────────────────────────────

def same_verb(start: Optional[str], end: Optional[str], german: bool) -> bool:
    if not start or not end:
        return False
    if german:
        return start == end
    return end in (start + "n", start + "d", start + "ed", start + start[-1] + "ed") or (
        start.endswith("y") and end == start[:-1] + "ied")


class Kitchen:
    def __init__(self, recipes: Dict[str, Recipe], german: bool, user_input: str, seed: int = 0) -> None:
        self.recipes = recipes
        self.german = german
        self.inputs = user_input.split()
        self.input_pos = 0
        self.steps = 0
        self.meal: List[str] = []
        self.liquefied = False
        self.rng = random.Random(seed)

    def cook(self, recipe: Recipe, bowls: Optional[List[List[Item]]] = None,
             dishes: Optional[List[List[Item]]] = None, depth: int = 0) -> List[Item]:
        if depth > MAX_DEPTH:
            raise ChefError("trop de sous-recettes imbriquées")
        bowls = [[Item(i.value, i.liquid) for i in b] for b in (bowls or [])]
        dishes = [[Item(i.value, i.liquid) for i in d] for d in (dishes or [])]
        ingredients = {name: Item(item.value, item.liquid) for name, item in recipe.ingredients.items()}
        method = recipe.method

        def bowl(n: int) -> List[Item]:
            while len(bowls) <= n:
                bowls.append([])
            return bowls[n]

        def dish(n: int) -> List[Item]:
            while len(dishes) <= n:
                dishes.append([])
            return dishes[n]

        def ingredient(name: Optional[str]) -> Item:
            if name not in ingredients:
                raise ChefError(f"ingrédient inconnu : « {name} »")
            return ingredients[name]

        def top(n: int, what: str) -> Item:
            if not bowl(n):
                raise ChefError(f"{what} : bol n° {n + 1} vide")
            return bowl(n)[-1]

        loops: List[Tuple[int, int, str]] = []
        pc = 0
        while pc < len(method):
            self.steps += 1
            if self.steps > MAX_STEPS:
                raise ChefError(f"arrêté après {MAX_STEPS} instructions (boucle infinie ?)")
            st = method[pc]
            op = st.op
            if op == "take":
                if self.input_pos >= len(self.inputs):
                    raise ChefError("la recette attend un nombre en saisie (Take … from refrigerator)")
                try:
                    ingredient(st.ingredient).value = int(self.inputs[self.input_pos])
                except ValueError:
                    raise ChefError(f"saisie « {self.inputs[self.input_pos]} » : nombre attendu")
                self.input_pos += 1
            elif op == "put":
                item = ingredient(st.ingredient)
                bowl(st.bowl).append(Item(item.value, item.liquid))
            elif op == "fold":
                if not bowl(st.bowl):
                    raise ChefError(f"Fold : bol n° {st.bowl + 1} vide")
                item = bowl(st.bowl).pop()
                target = ingredient(st.ingredient)
                target.value, target.liquid = item.value, item.liquid
            elif op in ("add", "remove", "combine", "divide"):
                item = top(st.bowl, op.capitalize())
                amount = ingredient(st.ingredient).value
                if op == "add":
                    item.value += amount
                elif op == "remove":
                    item.value -= amount
                elif op == "combine":
                    item.value *= amount
                else:
                    if amount == 0:
                        raise ChefError("Divide : division par zéro")
                    item.value = item.value // amount
            elif op == "adddry":
                bowl(st.bowl).append(Item(sum(i.value for i in ingredients.values() if not i.liquid), False))
            elif op == "liquefy":
                ingredient(st.ingredient).liquid = True
            elif op == "liquefybowl":
                for item in bowl(st.bowl):
                    item.liquid = True
                for item in dish(st.bowl):
                    item.liquid = True
                self.liquefied = True
            elif op in ("stir", "stirinto"):
                contents = bowl(st.bowl)
                if not contents:
                    raise ChefError(f"Stir : bol n° {st.bowl + 1} vide")
                count = st.number if op == "stir" else ingredient(st.ingredient).value
                for i in range(count):
                    if i + 1 >= len(contents):
                        break
                    contents[-i - 1], contents[-i - 2] = contents[-i - 2], contents[-i - 1]
            elif op == "mix":
                self.rng.shuffle(bowl(st.bowl))
            elif op == "clean":
                bowl(st.bowl).clear()
            elif op == "pour":
                dish(st.dish).extend(Item(i.value, i.liquid) for i in bowl(st.bowl))
            elif op == "verb":
                end = next((j for j in range(pc + 1, len(method))
                            if method[j].op == "until" and same_verb(st.verb, method[j].verb, self.german)), None)
                if end is None:
                    raise ChefError(f"boucle « {st.verb} » sans fin")
                if ingredient(st.ingredient).value <= 0:
                    pc = end + 1
                    continue
                loops.insert(0, (pc, end, st.verb or ""))
            elif op == "until":
                if not loops:
                    raise ChefError(f"« {st.text} » sans début de boucle")
                if st.ingredient:
                    ingredient(st.ingredient).value -= 1
                pc = loops.pop(0)[0]
                continue
            elif op == "setaside":
                if not loops:
                    raise ChefError("Set aside hors d'une boucle")
                pc = loops.pop(0)[1] + 1
                continue
            elif op == "serve":
                aux = self.recipes.get(st.aux or "")
                if aux is None:
                    raise ChefError(f"sous-recette inconnue : « {st.aux} »")
                bowl(0).extend(self.cook(aux, bowls, dishes, depth + 1))
            elif op == "refrigerate":
                if st.number > 0 and depth == 0:
                    self.serve(dishes, st.number)
                return bowls[0] if bowls else []
            pc += 1
        if recipe.serves > 0 and depth == 0:
            self.serve(dishes, recipe.serves)
        return bowls[0] if bowls else []

    def serve(self, dishes: List[List[Item]], count: int) -> None:
        for dish in dishes[:count]:
            self.meal.append("".join(chr(i.value) if i.liquid else str(i.value) for i in reversed(dish)))


FOODS = (
    "sugar", "flour", "butter", "eggs", "milk", "salt", "pepper", "honey", "vanilla", "cinnamon",
    "cocoa", "cream", "yeast", "rice", "oats", "almonds", "walnuts", "raisins", "apples", "pears",
    "lemons", "oranges", "carrots", "potatoes", "onions", "garlic", "tomatoes", "basil", "thyme", "parsley",
    "ginger", "nutmeg", "cloves", "saffron", "olive oil", "water", "broth", "wine", "vinegar", "mustard",
    "cheese", "ham", "bacon", "chicken", "beef", "salmon", "shrimps", "mushrooms", "spinach", "peas",
    "beans", "lentils", "corn", "zucchinis", "leeks", "celery", "cabbage", "plums", "cherries", "berries",
    "figs", "dates", "coconut", "pistachios", "hazelnuts", "chocolate", "caramel", "jam", "syrup", "molasses",
)


def generate(text: str) -> str:
    """Recette qui sert ``text`` : un ingrédient liquide par caractère, empilés à l'envers."""
    names: Dict[str, str] = {}
    for char in text:
        if char not in names:
            index = len(names)
            base = FOODS[index % len(FOODS)]
            names[char] = base if index < len(FOODS) else f"{base} {index // len(FOODS) + 1}"
    ingredients = "\n".join(f"{ord(char)} ml {name}" for char, name in names.items())
    method = "\n".join(f"Put {names[char]} into the mixing bowl." for char in reversed(text))
    return ("Secret Message Souffle.\n\n"
            f"Ingredients.\n{ingredients}\n\n"
            f"Method.\n{method}\nLiquefy contents of the mixing bowl.\n"
            "Pour contents of the mixing bowl into the baking dish.\n\n"
            "Serves 1.\n")


def run(text: str, user_input: str = "") -> Tuple[List[str], Optional[str], bool]:
    """Sortie (un texte par plat servi), erreur éventuelle, liquéfaction faite ou non."""
    recipes, main, german = parse(text)
    kitchen = Kitchen(recipes, german, user_input)
    try:
        kitchen.cook(main)
    except ChefError as exc:
        return kitchen.meal, str(exc), kitchen.liquefied
    except (ValueError, OverflowError) as exc:
        return kitchen.meal, f"valeur impossible à servir ({exc})", kitchen.liquefied
    return kitchen.meal, None, kitchen.liquefied


class ChefPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "chef"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = str(inputs.get("text", "") or "")
        if not text.strip():
            return self._error_response("Aucun texte fourni", start)
        if str(inputs.get("mode", "decode") or "decode").lower() == "encode":
            recipe = generate(text)
            meal, error, _ = run(recipe)
            if "".join(meal) != text or error:
                return self._error_response("Chef : la recette générée ne redonne pas le texte.", start)
            return self._ok_response([self._make_result(recipe, 1.0, {"mode": "encode"}, {"verified": True},
                                                        result_id="result_1")],
                                     "Recette Chef générée et vérifiée", start)
        try:
            meal, error, liquefied = run(text, str(inputs.get("program_input", "") or ""))
        except ChefError as exc:
            return self._error_response(f"Chef : {exc}.", start)
        output = "".join(meal)
        if not output:
            return self._error_response("Chef : la recette ne sert rien" + (f" ({error})" if error else "") + ".", start)
        metadata: Dict[str, Any] = {"dishes": meal}
        if error:
            metadata["error"] = error
        if not liquefied and not any(ch.isalpha() for ch in output):
            metadata["note"] = ("rien n'a été liquéfié : les valeurs sortent en nombres. Ajouter « Liquefy contents "
                                "of the mixing bowl. » avant de verser pour obtenir des caractères")
        result = self._make_result(output, 0.9 if not error else 0.6, {"mode": "decode"}, metadata,
                                   result_id="result_1")
        return self._ok_response([result], "Recette Chef cuisinée" + (f" — arrêt : {error}" if error else ""), start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return ChefPlugin().execute(inputs)
