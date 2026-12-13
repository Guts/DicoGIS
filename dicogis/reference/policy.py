#! python3  # noqa: E265

"""How DicoGIS uses the contexts of the reference: the user's policy.

The reference only describes the datasets an attribute applies to. Whether an attribute
whose context isn't met still describes a field is chosen here, at three levels, the
most precise winning:

1. general: DICOGIS_REFERENCE_CONTEXT_MODE, strict (default) or lenient;
2. by dataset: rules "pattern=mode" of DICOGIS_REFERENCE_CONTEXT_RULES, the pattern
   (fnmatch, case ignored) applying to the path of the file or to
   service/schema.table for PostGIS, the first matching rule winning;
3. by attribute: rules "attribute:<id>=mode" of the same variable, <id> being the
   identifier of the attribute in the reference, e.g. fr-FR/bati/hauteur.

The same modes apply to the dataset models: strict requires the share of the fields of
the schema, lenient only the criteria of the model; rules "model:<id>=mode" set the
mode of one model, e.g. model:fr-FR/cnig/friches=lenient.

Rules are separated by ";", e.g.
``*/bdtopo/*=lenient;attribute:fr-FR/bati/hauteur=strict``.
"""

# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from os import getenv

# project
from dicogis.reference.catalog import ContextMode


# ##############################################################################
# ########## Globals ###############
# ##################################

# environment variable giving the general mode: strict or lenient
CONTEXT_MODE_ENV_VAR = "DICOGIS_REFERENCE_CONTEXT_MODE"

logger = logging.getLogger(__name__)

ATTRIBUTE_RULE_PREFIX = "attribute:"
MODEL_RULE_PREFIX = "model:"


# ##############################################################################
# ########## Classes ###############
# ##################################


@dataclass(frozen=True)
class ContextPolicy:
    """Mode of the contexts, in general, by dataset and by attribute.

    Attributes:
        mode: general mode
        dataset_rules: (pattern, mode) applying to the location of a dataset, in
            order
        attribute_modes: mode by attribute identifier, winning over the others
        model_modes: mode by dataset model identifier, winning over the others
    """

    mode: ContextMode = ContextMode.STRICT
    dataset_rules: tuple[tuple[str, ContextMode], ...] = ()
    attribute_modes: dict[str, ContextMode] = field(default_factory=dict)
    model_modes: dict[str, ContextMode] = field(default_factory=dict)

    @classmethod
    def from_environment(
        cls, mode: str | None = None, rules: str | None = None
    ) -> ContextPolicy:
        """Build the policy, from the environment for what isn't given.

        Invalid values are logged and ignored.

        Args:
            mode: general mode. Defaults to the DICOGIS_REFERENCE_CONTEXT_MODE
                environment variable, then to strict.
            rules: rules separated by ";". Defaults to the
                DICOGIS_REFERENCE_CONTEXT_RULES environment variable.

        Returns:
            the policy
        """
        general = _parse_mode(mode or getenv(CONTEXT_MODE_ENV_VAR), ContextMode.STRICT)
        dataset_rules: list[tuple[str, ContextMode]] = []
        attribute_modes: dict[str, ContextMode] = {}
        model_modes: dict[str, ContextMode] = {}
        for rule in (rules or getenv("DICOGIS_REFERENCE_CONTEXT_RULES") or "").split(
            ";"
        ):
            if not rule.strip():
                continue
            target, separator, value = rule.rpartition("=")
            target = target.strip()
            rule_mode = _parse_mode(value, None) if separator else None
            if not target or rule_mode is None:
                logger.warning(
                    f"Invalid rule of DICOGIS_REFERENCE_CONTEXT_RULES ignored: "
                    f"'{rule.strip()}'. Expected 'pattern=mode' or "
                    f"'{ATTRIBUTE_RULE_PREFIX}<id>=mode' or "
                    f"'{MODEL_RULE_PREFIX}<id>=mode', mode being "
                    f"{' or '.join(ContextMode)}."
                )
                continue
            if target.startswith(ATTRIBUTE_RULE_PREFIX):
                attribute_modes[target.removeprefix(ATTRIBUTE_RULE_PREFIX)] = rule_mode
            elif target.startswith(MODEL_RULE_PREFIX):
                model_modes[target.removeprefix(MODEL_RULE_PREFIX)] = rule_mode
            else:
                dataset_rules.append((target, rule_mode))
        return cls(
            mode=general,
            dataset_rules=tuple(dataset_rules),
            attribute_modes=attribute_modes,
            model_modes=model_modes,
        )

    def mode_for(self, location: str | None) -> ContextMode:
        """Determine the mode of a dataset.

        Args:
            location: path of the file, or service/schema.table for PostGIS

        Returns:
            mode of the first rule whose pattern matches it, the general one otherwise
        """
        if location:
            normalized = location.replace("\\", "/").casefold()
            for pattern, mode in self.dataset_rules:
                if fnmatchcase(normalized, pattern.replace("\\", "/").casefold()):
                    return mode
        return self.mode


# ##############################################################################
# ########## Functions #############
# ##################################


def _parse_mode(value: str | None, default: ContextMode | None) -> ContextMode | None:
    """Read a mode.

    Args:
        value: strict or lenient, case ignored
        default: returned when the value is empty or invalid

    Returns:
        the mode
    """
    if not value or not value.strip():
        return default
    try:
        return ContextMode(value.strip().casefold())
    except ValueError:
        if default is not None:
            logger.warning(
                f"Invalid mode of the reference's contexts: '{value}'. Using "
                f"'{default}'."
            )
        return default
