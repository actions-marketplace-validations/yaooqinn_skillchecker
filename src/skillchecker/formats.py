"""The JSON Schema formats that host schemas and `schema` rules use beyond the standard ones,
and the validator class that checks them."""
import math
import re
import unicodedata
from collections.abc import Iterator, Mapping, Sequence
from fractions import Fraction
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from jsonschema._utils import find_additional_properties
from jsonschema.protocols import Validator
from jsonschema.validators import extend

FORMATS = FormatChecker()


def strip_nfkc(value: object) -> object:
    """A string stripped, then NFKC-normalized, as the Agent Skills reference validator reads a
    name before its checks; any other value as is.
    https://github.com/agentskills/agentskills/blob/83021e2be457a9b6679148719c1f6074f0ad975e/skills-ref/src/skills_ref/validator.py#L37"""
    return unicodedata.normalize("NFKC", value.strip()) if isinstance(value, str) else value


@FORMATS.checks("agentskills-name")
def _agentskills_name(value: object) -> bool:
    """A name the Agent Skills reference validator accepts: after NFKC normalization, lowercase
    letters and digits of any script and single inner hyphens.
    https://github.com/agentskills/agentskills/blob/83021e2be457a9b6679148719c1f6074f0ad975e/skills-ref/src/skills_ref/validator.py#L25-L58"""
    if not isinstance(value, str):
        return True  # a type rule reports it
    name = strip_nfkc(value)
    return (bool(name) and name == name.lower() and not name.startswith("-")
            and not name.endswith("-") and "--" not in name
            and all(c.isalnum() or c == "-" for c in name))


# jsonschema's own `regex` check lets other errors than re.error through: a repeat count past
# Python's limit, such as x{4294967296}, raises OverflowError, one with more digits than int()
# converts raises ValueError, and groups nested some hundreds deep raise RecursionError (#450).
REGEX_ERRORS = (re.error, OverflowError, ValueError, RecursionError)


@FORMATS.checks("regex", raises=REGEX_ERRORS)
def is_regex(value: object) -> bool:
    """A pattern Python's `re` compiles; any other value as valid, as a type rule reports it."""
    return not isinstance(value, str) or bool(re.compile(value))


@FORMATS.checks("finite")
def _finite(value: object) -> bool:
    """Not NaN or an infinity, which YAML 1.1 reads from .nan and .inf; a parser that keeps
    scalars as text, as VS Code's does, finds no number there."""
    return not isinstance(value, float) or float("-inf") < value < float("inf")


@FORMATS.checks("integer-literal")
def _integer_literal(value: object) -> bool:
    """Not a float: JSON Schema's integer type also takes 2.0, which an integer pattern on the
    scalar's text, as in VS Code, rejects."""
    return not isinstance(value, float)


_JSONSCHEMA_MULTIPLE_OF = Draft202012Validator.VALIDATORS["multipleOf"]
_JSONSCHEMA_ADDITIONAL_PROPERTIES = Draft202012Validator.VALIDATORS["additionalProperties"]
_JSONSCHEMA_UNIQUE_ITEMS = Draft202012Validator.VALIDATORS["uniqueItems"]


def _multiple_of(validator: Validator, multiple: float, instance: Any,
                 schema: dict) -> Iterator[ValidationError]:
    """jsonschema's multipleOf, which divides in floats. .inf and .nan are a multiple of no
    number, as jsonschema finds under an int multipleOf; under a float one it raises on them. An
    int past the float range, such as YAML's 0x followed by 300 f's, makes it raise
    OverflowError; then the answer is exact, as in jsonschema's own fallback for a quotient past
    the float range. check_schema in config keeps `multiple` finite."""
    if isinstance(instance, float) and not math.isfinite(instance):
        yield ValidationError(f"{instance!r} is not a multiple of {multiple}")
        return
    try:
        yield from list(_JSONSCHEMA_MULTIPLE_OF(validator, multiple, instance, schema))
    except OverflowError:
        if (Fraction(instance) / Fraction(multiple)).denominator != 1:
            yield ValidationError(f"{instance!r} is not a multiple of {multiple}")


def _additional_properties(validator: Any, additional: Any, instance: Any,
                           schema: dict) -> Iterator[ValidationError]:
    """jsonschema's additionalProperties, with a subschema checked on the other keys in the
    mapping's order. jsonschema checks them in a set's order, which follows the hash of each key
    and so of text a finding may hide; that order numbers findings that show alike (see
    model.number). An error under a null key has that key in its path, which jsonschema's
    descend leaves out, as it reads a path of None as no path (#283)."""
    if validator.is_type(instance, "object") and validator.is_type(additional, "object"):
        for extra in find_additional_properties(instance, schema):
            for error in validator.descend(instance[extra], additional, path=extra):
                if extra is None:
                    error.path.appendleft(None)
                yield error
    else:
        yield from _JSONSCHEMA_ADDITIONAL_PROPERTIES(validator, additional, instance, schema)


def _unique_keys(items: list) -> list[int]:
    """For each item, a number equal to another's just when jsonschema finds the two items
    equal: a string by its text, true and false apart from 1 and 0, a sequence (a YAML tuple or
    binary too) and a mapping by their items, any other value, such as a number or a YAML set,
    as Python compares it. So nan is equal to no other value, unless the reader gave one object
    for both, as PyYAML does (#451). Each distinct value gets one number, which a container's
    own parts hold, so a container a YAML alias repeats is read once and a part hashes in time
    by its own items. Recursive, as jsonschema's own comparison is."""
    numbers: dict[tuple, int] = {}
    containers: dict[int, int] = {}  # by id: each is alive in `items` while this runs

    def number(value: Any) -> int:
        if isinstance(value, (str, bool)):
            return numbers.setdefault((type(value), value), len(numbers))
        if not isinstance(value, (Sequence, Mapping, set, frozenset)):
            return numbers.setdefault((object, value), len(numbers))
        if id(value) not in containers:
            parts = ((Mapping, frozenset((key, number(item)) for key, item in value.items()))
                     if isinstance(value, Mapping)
                     else (Sequence, tuple(map(number, value))) if isinstance(value, Sequence)
                     else (set, frozenset(value)))
            containers[id(value)] = numbers.setdefault(parts, len(numbers))
        return containers[id(value)]

    return [number(item) for item in items]


def _unique_items(validator: Validator, unique: bool, instance: Any,
                  schema: dict) -> Iterator[ValidationError]:
    """jsonschema's uniqueItems, by a key for each item, each looked up once. jsonschema sorts
    the items and compares neighbours, which nan, unordered with any number, can keep apart, as
    can [1] between two [true], and compares each pair of items that do not sort, such as
    objects, in time by their count squared (#451). An item too deep for its key, which reads
    all of it, is left to jsonschema, which compares two items only as deep as they agree, as
    before."""
    if unique and validator.is_type(instance, "array"):
        try:
            keys = _unique_keys(instance)
        except RecursionError:
            yield from _JSONSCHEMA_UNIQUE_ITEMS(validator, unique, instance, schema)
            return
        # Not jsonschema's message, which holds every item, a YAML alias each time it is given;
        # no finding shows it.
        first: dict[int, int] = {}
        for j, key in enumerate(keys):
            if first.setdefault(key, j) != j:
                yield ValidationError(f"item {j} repeats item {first[key]}")
                return


SchemaValidator = extend(Draft202012Validator, {"multipleOf": _multiple_of,
                                                "additionalProperties": _additional_properties,
                                                "uniqueItems": _unique_items})
