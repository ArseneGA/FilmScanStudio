"""Préréglages : points de départ ajustables (aucune prétention de calibration exacte)."""
from __future__ import annotations
from ..core.recipe import Recipe, Convert, Develop

# Chaque profil ne modifie que les champs listés (section -> {champ: valeur}).
BUILTIN: dict[str, dict] = {
    # ---- noir et blanc
    "Fomapan 100": {"convert": {"film_type": "bw_neg"}, "develop": {"contrast": 8}},
    "Fomapan 200": {"convert": {"film_type": "bw_neg"}, "develop": {"contrast": 5}},
    "Fomapan 400": {"convert": {"film_type": "bw_neg"}, "develop": {"contrast": 3, "shadows": 6}},
    "Ilford HP5 Plus": {"convert": {"film_type": "bw_neg"}, "develop": {"shadows": 8, "highlights": -4}},
    "Ilford FP4 Plus": {"convert": {"film_type": "bw_neg"}, "develop": {"contrast": 6, "highlights": -3}},
    "Kodak Tri-X": {"convert": {"film_type": "bw_neg"}, "develop": {"contrast": 10, "blacks": -4}},
    "Kodak T-Max": {"convert": {"film_type": "bw_neg"}, "develop": {"contrast": 3, "whites": 4}},
    "Rollei Infrared": {"convert": {"film_type": "bw_neg", "bw_weights": [0.65, 0.30, 0.05]},
                        "develop": {"contrast": 10, "highlights": -6}},
    # ---- couleur
    "Kodak Portra 160": {"convert": {"film_type": "color_neg", "wb_auto": True},
                         "develop": {"saturation": -6, "contrast": -4, "vibrance": 6}},
    "Kodak Portra 400": {"convert": {"film_type": "color_neg", "wb_auto": True},
                         "develop": {"saturation": -3, "contrast": -2, "vibrance": 8, "temperature": 3}},
    "Kodak Portra 800": {"convert": {"film_type": "color_neg", "wb_auto": True},
                         "develop": {"saturation": 0, "contrast": 0, "vibrance": 8, "temperature": 5}},
    "Kodak Gold": {"convert": {"film_type": "color_neg", "wb_auto": True},
                   "develop": {"saturation": 8, "temperature": 10, "contrast": 5}},
    "Kodak Ektar": {"convert": {"film_type": "color_neg", "wb_auto": True},
                    "develop": {"saturation": 18, "contrast": 8, "vibrance": 6}},
    "Kodak Vision3 500T": {"convert": {"film_type": "color_neg", "wb_auto": True},
                           "develop": {"contrast": -6, "highlights": -6, "saturation": -2}},
    "Redscale": {"convert": {"film_type": "color_neg", "wb_auto": False},
                 "develop": {"temperature": 25, "saturation": 12, "contrast": 6}},
}

NOTE = ("Points de départ, pas des simulations calibrées : ajustez-les à votre pellicule, "
        "votre développement et votre scanner.")


def apply_partial(recipe: Recipe, partial: dict) -> Recipe:
    r = recipe.copy()
    for section, vals in partial.items():
        target = getattr(r, section)
        for k, v in vals.items():
            if hasattr(target, k):
                setattr(target, k, v)
    return r


def partial_from_recipe(recipe: Recipe, sections=("convert", "develop")) -> dict:
    d = recipe.to_dict()
    return {s: d[s] for s in sections}
