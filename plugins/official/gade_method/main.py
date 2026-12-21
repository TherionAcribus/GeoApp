"""Plugin : méthode Gade — tirer d'un mot les variables A, B, C… d'une formule.

Proposée par le géocacheur danois Gade :
1. chaque lettre est remplacée par son rang dans l'alphabet (A = 1 … Z = 26) ;
   les nombres du texte sont gardés tels quels ;
2. tous les chiffres obtenus sont triés du plus petit au plus grand ;
3. les chiffres de 0 à 9 qui manquent sont ajoutés à la suite, dans l'ordre
   croissant (0 d'abord) : chaque chiffre figure au moins une fois ;
4. l'alphabet est écrit sous cette ligne : A prend le 1er chiffre, B le 2e…

« MyCache » : 13 25 3 1 3 8 5 -> 112333558 -> 11233355804679 -> A=1, B=1,
C=2, D=3, E=3, F=3, G=5, H=5, I=8, J=0, K=4, L=6, M=7, N=9.

Une formule (« N 48° 5A.BCD E 007° 1F.(G+H)I ») peut être donnée : les
variables y sont remplacées et les calculs entre parenthèses faits.
"""

from __future__ import annotations

import ast
import operator
import re
import string
import time
import unicodedata
from typing import Any, Dict, List, Tuple

try:
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.utils.coordinate_calculator import CoordinateCalculator
except ImportError:
    import sys as _sys, pathlib as _pathlib
    _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[3] / "backend"))
    from gc_backend.plugins.base import CipherPluginBase
    from gc_backend.utils.coordinate_calculator import CoordinateCalculator

LETTERS = string.ascii_uppercase


def values_of(text: str) -> List[Tuple[str, int]]:
    """(élément, valeur) : rang de chaque lettre (accents retirés), nombres du texte tels quels."""
    plain = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")
    out = []
    for token in re.findall(r"\d+|[A-Za-z]", plain):
        out.append((token, int(token)) if token.isdigit() else (token, ord(token.upper()) - 64))
    return out


def gade_line(values: List[Tuple[str, int]]) -> Tuple[str, str, str]:
    """(chiffres triés, chiffres ajoutés, ligne complète)."""
    digits = "".join(sorted("".join(str(v) if not token.isdigit() else token for token, v in values)))
    missing = "".join(d for d in "0123456789" if d not in digits)
    return digits, missing, digits + missing


_OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
              ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}


def arithmetic(expression: str):
    """Valeur d'une expression faite seulement de nombres, + - * / % ^ et parenthèses (None sinon)."""
    expression = expression.replace("^", "**").replace("×", "*").replace("÷", "/")
    if not re.fullmatch(r"[\d\s.+\-*/%()]+", expression):
        return None

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = walk(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
            left, right = walk(node.left), walk(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("exposant trop grand")
            return _OPERATORS[type(node.op)](left, right)
        raise ValueError("expression non arithmétique")

    try:
        value = walk(ast.parse(expression, mode="eval"))
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError):
        return None
    return int(value) if isinstance(value, float) and value.is_integer() else value


def split_formula(formula: str) -> Tuple[str, str]:
    """Formule nord et formule est (une coordonnée complète), ou ("", "") si ce n'en est pas une."""
    match = re.match(r"^\s*([NS]\s*\S.*?)\s+([EWO]\s*\d.*)$", formula.strip(), flags=re.I)
    return (match.group(1), match.group(2)) if match else ("", "")


class GadeMethodPlugin(CipherPluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.name = "gade_method"
        self.version = "1.0.0"

    def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        start = time.time()
        text = self._text(inputs)
        values = values_of(text)
        if not values:
            return self._error_response("Le texte ne contient ni lettre ni nombre.", start)
        digits, missing, line = gade_line(values)
        notes = []
        if len(line) > 26:
            notes.append(f"{len(line)} chiffres pour 26 lettres : les {len(line) - 26} derniers sont ignorés.")
            line = line[:26]
        variables = {LETTERS[i]: int(d) for i, d in enumerate(line)}
        assignment = ", ".join(f"{k}={v}" for k, v in variables.items())
        metadata = {
            "values": [v for _t, v in values],
            "sorted_digits": digits,
            "added_digits": missing,
            "line": line,
            "variables": variables,
        }
        if notes:
            metadata["notes"] = notes
        results = [self._make_result(assignment, 0.9, {"output": "variables"}, {**metadata, "description": "variables"},
                                     result_id="result_1")]
        summary = assignment
        formula = str(inputs.get("formula", "") or "").strip()
        if formula:
            calculator = CoordinateCalculator()
            north, east = split_formula(formula)
            if north:
                computed = calculator.calculate_coordinates(north, east, variables)
                if computed.get("status") != "success":
                    return self._error_response(f"Formule : {computed.get('error', 'calcul impossible')}", start)
                output = computed["coordinates"]["ddm"]
                extra = {"coordinates": computed["coordinates"], "substituted": computed["calculation_steps"]}
            else:
                # Pas une coordonnée : chaque majuscule est une variable (même un N ou un E en tête),
                # sauf dans un mot qui a des minuscules (« Station »).
                groups = [g for g in re.findall(r"[A-Za-z]+", formula) if g.isupper()]
                unknown = sorted({c for g in groups for c in g if c not in variables})
                if unknown:
                    return self._error_response(f"Formule : variables sans valeur ({', '.join(unknown)}).", start)
                substituted = re.sub(r"[A-Za-z]+", lambda m: "".join(str(variables[c]) for c in m.group(0))
                                     if m.group(0).isupper() else m.group(0), formula)
                extra = {"substituted": substituted}
                value = arithmetic(substituted)
                if value is not None:
                    output = str(value)
                else:  # du texte autour : les calculs entre parenthèses seulement
                    output = re.sub(r"\(([^()]*)\)", lambda m: str(v) if (v := arithmetic(m.group(1))) is not None
                                    else m.group(0), substituted)
            results.insert(0, self._make_result(output, 0.95, {"output": "formula", "formula": formula},
                                                {**metadata, **extra, "description": "formule calculée"},
                                                result_id="result_0"))
            summary = f"{output} ({assignment})"
        return self._ok_response(results, summary, start)


def execute(inputs: Dict[str, Any]) -> Dict[str, Any]:
    return GadeMethodPlugin().execute(inputs)
