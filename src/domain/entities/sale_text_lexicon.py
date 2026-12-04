"""Immutable vocabularies for reading the contents of a second-hand sale.

All patterns run on text already folded by ``sale_terms`` (casefolded, without
accents, punctuation reduced to spaces, list separators reduced to ``+``).
They contain no nested quantifiers, so matching is linear in the text length.
"""

import re
from typing import Final

NUMBER: Final = r"(?:\d+|un|una|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)"
NUMBER_WORDS: Final = {
    "un": 1,
    "una": 1,
    "uno": 1,
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
}

# A clause starting with these words talks about something other than the
# items for sale (wanted, traded, excluded, compatible or sold elsewhere).
CONTEXT: Final = re.compile(
    r"\b(?:busco|buscando|cambio por|tambien vendo|no incluye|"
    r"no viene con|compatible con|referencia a)\b"
)
SOLD_SEPARATELY: Final = re.compile(r"\b(?:vendido|disponible) por separado\b")
LOT_CONTEXT: Final = re.compile(r"\b(?:lote|lot|pack|bundle)\b")
TOGETHER: Final = re.compile(
    r"\b(?:lote|lot|pack|bundle|juntos|juntas|ambos|ambas|"
    r"incluye|contiene|todo por|precio total|en total)\b"
)
INCLUDES: Final = re.compile(r"^(?:incluye|contiene)\b")

# Declared number of games for the whole sale ("lote de 3", "dos videojuegos").
COUNT_CLAIM: Final = re.compile(
    rf"\b(?:(?:lote|pack|bundle) (?:de )?)?({NUMBER}) (?:juegos|videojuegos|games|titulos)\b"
    rf"|\b(?:lote|pack|bundle) (?:de )?({NUMBER})\b"
    r"(?! ?(?:x|copias|unidades|ejemplares|knownitem)\b)"
)
# An unstated number of copies: a quantity conflict, never extra content.
UNCERTAIN_COPIES: Final = re.compile(r"\bvarias (?:copias|unidades)\b")
UNIT_QUANTITY: Final = re.compile(rf"\b{NUMBER} (?:copias|unidades|ejemplares)\b")
LEADING_MULTIPLIER: Final = re.compile(rf"\b{NUMBER} ?x ?(?=knownitem\b)")
TRAILING_MULTIPLIER: Final = re.compile(rf"(?<=knownitem) x ?{NUMBER}\b")
LOT_HEADING: Final = re.compile(
    r"(?:(?:partial|mixed platforms) )?(?:lote|lot|pack|bundle)(?: (?:partial|mixed platforms))?"
)
PLATFORM_BRANDS: Final = re.compile(r"\b(?:nintendo|playstation|play station)\b")

# Physical state that can remove value from an item: always blocks.
CONDITION_RISK: Final = re.compile(
    r"\b(?:no (?:funciona|funcionan|lee|leen|arranca|arrancan|carga|cargan)"
    r"|rot[oa]s?|rayad[oa]s?|defectuos[oa]s?|averiad[oa]s?"
    r"|sin (?:disco|discos|juego|cartucho|cartuchos)|falta|faltan"
    r"|cajas? vacias?|solo (?:la |el |las |los )?(?:caja|cajas|caratula|caratulas|manual)"
    # Format: a missing box, cover or manual changes what a copy is worth.
    r"|sin (?:caja|cajas|manual|manuales|caratula|caratulas|portada|instrucciones)"
    r"|solo (?:el |los )?(?:disco|discos|cartucho|cartuchos)"
    r"|broken|scratched|not working|disc missing|case only|box only|empty (?:case|box)"
    r"|disc only|cartridge only|no case|no box|no manual)\b"
)

# Positive "sin ..." wording ("sin estrenar"): neutral, removed before reading products.
POSITIVE_SIN_PHRASES: Final = re.compile(
    r"\bsin (?:estrenar|abrir|usar|uso|rayas|aranazos|golpes|marcas)\b"
)

# Logistics wording. Only a place or channel introduced by a preposition may
# follow it; any other word after it is still read as possible content.
DELIVERY: Final = re.compile(
    r"\b(?:entrega|entrego|entregas|recogida|recoger|recojo|en mano|envio|envios|"
    r"shipping|pick up|pickup)\b"
)
DELIVERY_PLACE_PREPOSITIONS: Final = frozenset({"en", "a", "por", "desde", "hasta", "zona", "in"})
# "envío o entrega en mano": alternatives between delivery options.
DELIVERY_CONNECTORS: Final = frozenset({"o", "u", "or"})

# Words that describe the sale itself, never the identity of a product.
NOISE_WORDS: Final = frozenset(
    {
        # Lot vocabulary and grammar.
        "lote",
        "lot",
        "pack",
        "bundle",
        "juegos",
        "juego",
        "videojuego",
        "videojuegos",
        "incluye",
        "contiene",
        "incluido",
        "incluidos",
        "incluida",
        "incluidas",
        "vendo",
        "vende",
        "venden",
        "venta",
        "de",
        "del",
        "el",
        "la",
        "los",
        "las",
        "un",
        "una",
        "unos",
        "unas",
        "y",
        "a",
        "al",
        "para",
        "en",
        "con",
        "por",
        "se",
        "es",
        "son",
        "esta",
        "estan",
        "muy",
        "su",
        "sus",
        "mi",
        "mis",
        "copias",
        "unidades",
        "ejemplares",
        "juntos",
        "juntas",
        "ambos",
        "ambas",
        "todo",
        "todos",
        "todas",
        "toda",
        "total",
        "precio",
        "euros",
        "euro",
        "eur",
        # Neutral or positive condition.
        "completo",
        "completos",
        "buen",
        "bueno",
        "buena",
        "buenos",
        "buenas",
        "bien",
        "perfecto",
        "perfecta",
        "perfectos",
        "perfectas",
        "perfectamente",
        "estado",
        "funciona",
        "funcionan",
        "funcionando",
        "probado",
        "probados",
        "probada",
        "probadas",
        "testeado",
        "testeados",
        "fisico",
        "fisicos",
        "precintado",
        "precintados",
        "nuevo",
        "nuevos",
        "nueva",
        "nuevas",
        "como",
        "usado",
        "usados",
        "usada",
        "usadas",
        "poco",
        "uso",
        "cuidado",
        "cuidados",
        "impecable",
        "impecables",
        "caja",
        "manual",
        # Courtesy and commercial wording.
        "regalo",
        "cumpleanos",
        "repetido",
        "repetidos",
        "repetida",
        "repetidas",
        "envio",
        "envios",
        "gratis",
        "urgente",
        "oferta",
        "negociable",
        "wallapop",
        "correos",
        # Minimal English sale wording.
        "all",
        "working",
        "works",
        "tested",
        "condition",
        "perfect",
        "only",
        "included",
    }
)

# Words too generic to identify a game in a partial reference ("no incluye el ...").
GENERIC_NAME_LEADS: Final = frozenset(
    {"the", "el", "la", "los", "las", "de", "del", "a", "an", "new", "super"}
)
