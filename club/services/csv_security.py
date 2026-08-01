"""Protection des exports CSV contre l'injection de formules."""

CSV_FORMULA_PREFIXES = ("=", "+", "-", "@")


def securiser_cellule_csv(valeur) -> str:
    if valeur is None:
        return ""
    texte = str(valeur)
    if texte.lstrip(" \t\r\n").startswith(CSV_FORMULA_PREFIXES):
        return "'" + texte
    return texte
