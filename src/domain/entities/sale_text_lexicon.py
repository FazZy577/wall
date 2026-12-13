"""Immutable vocabularies for reading the contents of a second-hand sale.

All patterns run on text already folded by ``sale_terms`` (casefolded, without
accents, punctuation reduced to spaces, list separators reduced to ``+``).
They contain no nested quantifiers, so matching is linear in the text length.
"""

import re
from typing import Final

NUMBER: Final = (
    r"(?:\d+|un|una|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez"
    # 3A-1 a): counts written in words beyond ten ("colección de doce juegos").
    r"|once|doce|trece|catorce|quince|dieciseis|diecisiete|dieciocho|diecinueve|veinte)"
)
NUMBER_WORDS: Final = {
    "once": 11,
    "doce": 12,
    "trece": 13,
    "catorce": 14,
    "quince": 15,
    "dieciseis": 16,
    "diecisiete": 17,
    "dieciocho": 18,
    "diecinueve": 19,
    "veinte": 20,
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
    # 7-1 (P-2, Pokemon Sword): the case named otherwise, and "no tiene caja".
    r"|sin (?:carcasa|carcasas|estuche|estuches|funda|fundas)"
    # ... but "no tiene la caja rota" denies damage, it does not say the box is missing.
    r"|no (?:tiene|tengo|lleva|trae) (?:la |su )?(?:caja|caratula|carcasa)"
    r"(?! (?:rota|roto|rotas|rayada|rayadas|danada|danadas|estropeada|estropeadas"
    r"|golpeada|golpeadas|abierta|sucia|despegada|desgastada|marcada|marcas|golpes"
    r"|aranazos|rayas|rayones|desperfectos|danos)\b)"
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

# Neutral or positive condition of a copy: never the identity of a product.
# Part of NOISE_WORDS, and with STATE_WORDS the category c) that 3A-2 reuses
# in the comparable identity residue.
CONDITION_WORDS: Final = frozenset(
    {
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
    }
)

# Words that describe the sale itself, never the identity of a product.
NOISE_WORDS: Final = CONDITION_WORDS | frozenset(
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

# --- 3A-1: lot wording that is not content -------------------------------------
# Every entry belongs to one category, documented in docs/lexicon/README.md:
# a) template headers, b) logistics and commerce, c) neutral or positive state,
# d) format. No entry may fit only one listing (places, shops, unique phrases).

# a) A clause made ONLY of these words (plus a count, checked against the
# detected games as before, and the detected games' platforms) is a template
# header: COUNT_CLAIM with a count, NOISE without one.
HEADER_LOT_WORDS: Final = frozenset({"lote", "lot", "pack", "bundle", "coleccion", "conjunto"})
HEADER_GAME_WORDS: Final = frozenset(
    {"juegos", "juego", "videojuegos", "videojuego", "titulos", "titulo", "games", "game"}
)
HEADER_CONNECTORS: Final = frozenset(
    {"de", "del", "para", "la", "las", "el", "los", "con", "en", "y", "compuesto", "of", "for"}
)
HEADER_ADJECTIVES: Final = frozenset(
    {
        "variados",
        "variadas",
        "original",
        "originales",
        "fisico",
        "fisicos",
        "fisica",
        "fisicas",
        "diversos",
        "distintos",
    }
)
# The console only as the header's destination ("para la consola PS4"); a
# console offered with the games ("lote de juegos y consola") stays content.
# It must follow a game word: "lote de consola y juegos" is a console for sale.
HEADER_CONSOLE: Final = re.compile(
    r"\b((?:videojuegos?|juegos?|titulos?|games?)\b[^+]*?)"
    r" (?:para|de|for) (?:la |las |el |the )?(?:consolas?|console)\b"
)

# b) Logistics and commerce phrases. Removed as whole phrases, so a product
# written after them is still read ("precio fijo FIFA 19"); delivery wording
# keeps its 1B-2 rule (``DELIVERY``).
COMMERCE_PHRASES: Final = re.compile(
    r"\b(?:envios? (?:muy )?rapidos?|(?:fast|quick) shipping"
    r"|(?:los )?precios? (?:es |son )?(?:no )?(?:es |son )?(?:fijos?|negociables?|cerrados?)"
    r"|no negociables?|fixed price"
    r"|(?:no )?(?:acepto|admito) ofertas|bloqueo ofertas"
    r"|no (?:hago |acepto |admito )?cambios?|no trades"
    r"|descuentos? (?:por|en) lotes?"
    r"|solo(?= (?:recogida|recoger|envio|envios|entrega|en mano)\b))\b"
)

# The game's own paperwork and media, singular only (3A-2 adds "cartucho", the
# Switch counterpart of "disco"). Part of c); in a comparable's TITLE they are
# not neutral, because "X caja" or "X cartucho" can be the whole sale.
GAME_MEDIA_WORDS: Final = frozenset(
    {"disco", "cartucho", "portada", "caratula", "folleto", "mapa", "libreto", "instrucciones"}
)

# c) Neutral or positive state of the game: how it works, its languages and the
# paperwork of its own box. Singular paperwork only: "seis caratulas" is a lot
# of covers, not a game's cover. The risk lexicon (``CONDITION_RISK``) is read
# first and still blocks ("no funciona", "sin caja", "solo cartucho").
STATE_WORDS: Final = GAME_MEDIA_WORDS | frozenset(
    {
        "correctamente",
        "perfectly",
        # Languages of the game.
        "idioma",
        "idiomas",
        "multi",
        "multiidioma",
        "multilenguaje",
        "textos",
        "voces",
        "subtitulos",
        "disponibles",
        "espanol",
        "castellano",
        "ingles",
        "frances",
        "italiano",
        "aleman",
        "portugues",
        "language",
        "languages",
        "spanish",
        "english",
        "french",
        "italian",
        "german",
        # A sealed copy (3A-2), like "precintado".
        "sellado",
        "sellada",
        "sellados",
        "selladas",
    }
)
# A reference to the listing's own photos ("idiomas en la ultima foto", "ver
# fotos"), removed as a phrase: never a product (3A-2, c).
PHOTO_REFERENCE: Final = re.compile(
    r"\b(?:(?:en|ver|mira|mirar) )?(?:la |las |el |los )?(?:ultimas? |primeras? )?"
    r"(?:fotos?|fotografias?|imagen|imagenes)\b"
)
# Category c) as one source: the condition words of NOISE_WORDS and STATE_WORDS.
NEUTRAL_STATE_WORDS: Final = CONDITION_WORDS | STATE_WORDS
# What a comparable's title may not leave unexplained (see GAME_MEDIA_WORDS).
PACKAGING_WORDS: Final = GAME_MEDIA_WORDS | {"caja", "manual"}

# d) Format. "PlayStation 4" and "Play Station 4" are spelled "ps4" before the
# detected platforms are removed, so a parenthesis holding only the platform
# ("(PlayStation 4)") is noise; any other platform keeps blocking (3C).
PLATFORM_SPELLING: Final = re.compile(r"\b(?:playstation|play station) ([2-5])\b")
# A dot after a title abbreviation ("Super Smash Bros. Ultimate", "Dr. Kawashima",
# "Vol. 2") or between two letters without a space ("Gear.Club") is part of the
# title, not the end of a clause (3B-1). Whole words only: "test." still ends one.
TITLE_ABBREVIATIONS: Final = frozenset({"bros", "dr", "mr", "mrs", "jr", "st", "vol", "vs", "lt"})

# --- 3B-1: title candidates ------------------------------------------------------
# What a list element of a lot is when it is not a title. Documented, category by
# category, in docs/lexicon/README.md ("Candidatos a título"). Only used to pick the
# titles to look up; they never make a fragment noise or a lot eligible.
TITLE_CANDIDATE_CATEGORIES: Final = {
    "venta": (
        "compra",
        "compras",
        "descuento",
        "descuentos",
        "hago",
        "lotes",
        "navidad",
        "perfil",
        "precios",
        "reservada",
        "reservado",
        "vendida",
        "vendido",
        "vendidos",
    ),
    "logística": ("correos", "envios", "inpost", "mensajeria"),
    "desgaste": ("aranazos", "falsa", "falso", "golpes", "marcas", "rayas", "senales"),
    "unidades": ("cajas", "caratulas", "cartuchos", "discos", "fundas", "manuales"),
    "región y clasificación": ("clasificacion", "espana", "ntsc", "pal", "pegi"),
    "accesorios y otros productos": (
        "auriculares",
        "cable",
        "cables",
        "carcasa",
        "carcasas",
        "cascos",
        "figura",
        "figuras",
        "mando",
        "mandos",
        "muneca",
        "placa",
        "volante",
        "volantes",
    ),
    "funcionamiento": ("error", "errores", "falla", "fallo", "instalar"),
}
TITLE_STOP_WORDS: Final = frozenset(
    word for words in TITLE_CANDIDATE_CATEGORIES.values() for word in words
)
# A Spanish word for "game" or "title" makes an element a sentence about the lot.
TITLE_GAME_WORDS: Final = frozenset(
    {"juego", "juegos", "videojuego", "videojuegos", "titulo", "titulos"}
)
# Connectors of a sentence, never of a list element.
TITLE_SENTENCE_WORDS: Final = frozenset({"aunque", "cuando", "pero", "porque", "tambien"})
# Words that open a remark on the copy, not a title: "edición precintada".
TITLE_REMARK_LEADS: Final = frozenset({"edicion", "version"})
# Platform names, removed wherever they are in a normalized element (after
# PLATFORM_SPELLING). A title that contains one ("Wii Sports") loses it; the
# brand alone stays ("Nintendo Labo").
PLATFORM_NAMES: Final = re.compile(
    r"\b(?:ps ?[1-5]|psx|ps ?one|psp|ps ?vita|vita"
    r"|xbox(?: series [xs]| series| one| 360)?"
    r"|(?:nintendo )?switch(?: 2| oled| lite)?|(?:nintendo )?wii(?: u)?"
    r"|(?:nintendo |new )?(?:3ds|2ds)|nintendo ds|nds|ds|(?:nintendo )?game ?cube)\b"
)

# --- 3B-2: IGDB aliases ----------------------------------------------------------
# An alternative name equal (once normalized) to one of these is an edition or a
# product family, not a name of one game: it is never stored as an alias.
# Documented in docs/lexicon/README.md ("Alias de IGDB (3B-2)").
GENERIC_ALIAS_WORDS: Final = frozenset(
    {
        "anniversary",
        "anniversary edition",
        "bundle",
        "classic",
        "coleccion",
        "collection",
        "collectors edition",
        "complete",
        "complete edition",
        "definitive",
        "definitive edition",
        "deluxe",
        "deluxe edition",
        "edicion",
        "edition",
        "game of the year",
        "game of the year edition",
        "gold",
        "gold edition",
        "goty",
        "goty edition",
        "hd",
        "limited edition",
        "pack",
        "premium",
        "premium edition",
        "remaster",
        "remastered",
        "special edition",
        "standard",
        "standard edition",
        "trilogy",
        "ultimate",
        "ultimate edition",
    }
)

LOT_LEXICON_CATEGORIES: Final = {
    "a": tuple(sorted(HEADER_LOT_WORDS | HEADER_GAME_WORDS | HEADER_CONNECTORS | HEADER_ADJECTIVES))
    + ("para la consola", "once ... veinte"),
    "b": (
        "envio rapido",
        "fast shipping",
        "precio fijo",
        "precio negociable",
        "precio cerrado",
        "no negociable",
        "fixed price",
        "acepto ofertas",
        "bloqueo ofertas",
        "no hago cambios",
        "no trades",
        "descuento por lote",
        "solo recogida",
    ),
    "c": tuple(sorted(STATE_WORDS)) + ("referencia a las fotos",),
    "d": (
        "PlayStation N = psN",
        "inicial con punto",
        "(plataforma)",
        "abreviatura de título",
        "palabra.Palabra",
    ),
}

# --- 3A-2: the comparable filter ----------------------------------------------
# Same anti-overfit rules as 3A-1, documented in docs/lexicon/README.md.
# a) The identity residue reuses category c): the title admits NEUTRAL_STATE_WORDS
# but not PACKAGING_WORDS; a description sentence admits the lot reader's
# neutral words (NOISE_WORDS | STATE_WORDS). PHOTO_REFERENCE is removed in both.
# b) The game's own box or wrapping named in the DESCRIPTION is not another
# product. Never followed by "de", "del", "para", a brand, a platform or the
# console: "funda original de Nintendo", "funda original Switch OLED" or "funda
# original para la consola" is an accessory.
OWN_PACKAGING: Final = re.compile(
    r"\b(?:(?:caja|funda|estuche) (?:original|de origen)"
    r"|(?:en|con) su (?:propia )?(?:caja|funda|estuche))"
    r"(?! (?:de|del|para|nintendo|switch|sony|playstation|ps[1-5]|xbox|consolas?|console)\b)"
    r"|\b(?:protector (?:para el |contra el |del |de )?polvo|protector antipolvo)\b"
)
# c) A missing box or cover rejects a comparable. "No incluye / no viene con"
# is spelled "sin" so that the risk lexicon (CONDITION_RISK) reads it.
MISSING_PART: Final = re.compile(r"\bno (?:incluye|viene con|trae) (?:la |el |los |las |su |sus )?")

COMPARABLE_LEXICON_CATEGORIES: Final = {
    "a": ("NEUTRAL_STATE_WORDS", "NOISE_WORDS | STATE_WORDS", "PHOTO_REFERENCE", "PACKAGING_WORDS"),
    "b": (
        "caja original",
        "funda original",
        "estuche original",
        "en su funda",
        "con su caja",
        "protector para el polvo",
        "protector antipolvo",
    ),
    "c": ("CONDITION_RISK", "no incluye = sin", "no viene con = sin"),
}

# Words too generic to identify a game in a partial reference ("no incluye el ...").
GENERIC_NAME_LEADS: Final = frozenset(
    {"the", "el", "la", "los", "las", "de", "del", "a", "an", "new", "super"}
)
