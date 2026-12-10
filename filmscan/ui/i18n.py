"""Traduction : les textes sources sont en français ; l'anglais est un dictionnaire de substitution."""
_lang = "fr"

EN = {
 "Numérisation": "Scan", "Développement": "Develop", "Bibliothèque": "Library", "Export": "Export",
 "Scanner": "Scanner", "Détecter": "Detect", "Aperçu": "Preview", "Numériser": "Scan", "Annuler": "Cancel",
 "Résolution": "Resolution", "Mode": "Mode", "Cadres": "Frames", "Exposition matérielle": "Hardware exposure",
 "Tout sélectionner": "Select all", "Ajouter à la file": "Add to queue", "File d'attente": "Queue",
 "Lancer la file": "Run queue", "Journal de diagnostic": "Diagnostic log", "Non validé": "Not validated",
 "Validé": "Validated", "Pellicule": "Roll", "Pellicules": "Rolls", "Projet": "Project", "Nouvelle pellicule": "New roll",
 "Importer…": "Import…", "Rechercher": "Search", "Trier": "Sort", "Favoris": "Favorites", "Supprimer": "Delete",
 "Conversion": "Conversion", "Type de film": "Film type", "Automatique": "Automatic", "Négatif noir et blanc": "B&W negative",
 "Négatif couleur": "Colour negative", "Diapositive": "Slide", "Image positive": "Positive image", "Méthode": "Method",
 "Pipette base du film": "Film-base eyedropper", "Verrouiller pour la pellicule": "Lock for the roll",
 "Comparer les méthodes": "Compare methods", "Tonalité": "Tone", "Exposition": "Exposure", "Luminosité": "Brightness",
 "Contraste": "Contrast", "Hautes lumières": "Highlights", "Ombres": "Shadows", "Blancs": "Whites", "Noirs": "Blacks",
 "Couleur": "Colour", "Température": "Temperature", "Teinte": "Tint", "Saturation": "Saturation", "Vibrance": "Vibrance",
 "Courbes": "Curves", "Détail": "Detail", "Netteté": "Sharpening", "Clarté": "Clarity", "Réduction du bruit": "Noise reduction",
 "Réduction du grain": "Grain reduction", "Géométrie": "Geometry", "Rotation": "Rotation", "Redressement": "Straighten",
 "Recadrage": "Crop", "Détecter le cadre": "Detect frame", "Réinitialiser": "Reset", "Préréglages": "Presets",
 "Copier les réglages": "Copy settings", "Coller les réglages": "Paste settings", "Synchroniser la pellicule": "Sync roll",
 "Annuler (réglage)": "Undo", "Rétablir": "Redo", "Format": "Format", "Dossier": "Folder", "Nommage": "Naming",
 "Exporter": "Export", "Planche-contact": "Contact sheet", "Négatif brut": "Raw negative", "Positif": "Positive",
 "Les deux": "Both", "Qualité JPEG": "JPEG quality", "Côté long (px)": "Long side (px)", "Natif": "Native",
 "Mode démo": "Demo mode", "Langue": "Language", "Plein écran": "Full screen", "Zones écrêtées": "Clipping",
 "Avant / après": "Before / after", "Côte à côte": "Side by side", "Négatif / positif": "Negative / positive",
 "Ajuster": "Fit", "Prêt": "Ready", "Aucune image": "No image",
}


def set_lang(l: str):
    global _lang
    _lang = l


def lang() -> str:
    return _lang


def tr(s: str) -> str:
    return EN.get(s, s) if _lang == "en" else s
