# Léxico de lotes: lo que no es contenido (3A-1)

El lector de contenido de lotes (`src/domain/entities/sale_terms.py`) trata como
**contenido desconocido** (`unknown_extra`) cualquier palabra que no reconoce, y
eso bloquea el lote (AMBIGUOUS). Este léxico enumera la redacción de plantilla
que **no** describe un producto. Vive en `src/domain/entities/sale_text_lexicon.py`
(`LOT_LEXICON_CATEGORIES`) y cada entrada pertenece a una sola categoría a)–d).
Un test (`tests/unit/test_lot_lexicon_categories.py`) exige que cada entrada del
código aparezca aquí, en su sección.

## Reglas anti-sobreajuste

- Toda entrada nueva pertenece a una categoría a)–d) y se escribe en el código y aquí.
- Prohibidas las entradas que solo encajan con un anuncio concreto: nombres de
  lugares, de tiendas, frases únicas.
- Los tests unitarios usan frases SINTÉTICAS con variantes (mayúsculas, sin
  tildes, inglés básico), no frases copiadas de los fixtures reales.
- El léxico de riesgo (`CONDITION_RISK`) no se toca: se lee antes y sigue bloqueando.
- Contra-ejemplos que deben seguir bloqueando (están en los tests):
  - un producto detrás de la logística ("Entrega en mano FIFA 19", "Precio fijo FIFA 19");
  - "Lote de juegos: FIFA 19" y "Lote de juegos y mando";
  - "funciona perfectamente salvo el GTA";
  - "Incluye GTA V. Envío rápido.": el punto tras el numeral romano sigue
    separando frases, así que "Incluye GTA V. Mando." bloquea por "Mando".

## a) Cabeceras de plantilla

Una cláusula formada SOLO por palabras de lote, un conteo opcional, palabras de
juego, conectores, la plataforma de los juegos detectados y adjetivos genéricos
es una cabecera. Con conteo es `count_claim` (se valida contra los juegos
detectados, como antes: si no cuadra, bloquea); sin conteo es `noise`. Debe
contener al menos una palabra de lote o de juego. Cualquier otra palabra
("y mando", "con funda", ": FIFA 19") la convierte en contenido.

- Palabras de lote: `lote`, `lot`, `pack`, `bundle`, `coleccion`, `conjunto`.
- Palabras de juego: `juegos`, `juego`, `videojuegos`, `videojuego`, `titulos`,
  `titulo`, `games`, `game`.
- Conectores: `de`, `del`, `para`, `la`, `las`, `el`, `los`, `con`, `en`, `y`,
  `compuesto`, `of`, `for`.
- Adjetivos genéricos: `variados`, `variadas`, `original`, `originales`,
  `fisico`, `fisicos`, `fisica`, `fisicas`, `diversos`, `distintos`.
- `para la consola`: la consola solo como destino de la cabecera y siempre
  detrás de una palabra de juego ("videojuegos para la consola PS4", "juegos de
  las consolas"); "y consola" o "lote de consola y juegos" siguen siendo contenido.
- `once ... veinte`: conteos escritos en letra de 11 a 20 ("colección de doce juegos").

`original`/`originales` NO entran en las palabras de ruido generales (auditoría
1B-2): solo se aceptan dentro de una cabecera completa.

## b) Logística y comercio

Frases completas que se eliminan como frase; una palabra suelta no basta, y lo
que venga detrás se sigue leyendo ("Precio fijo FIFA 19" bloquea). La regla 1B-2
de entrega se mantiene: tras una palabra de entrega solo puede venir un lugar o
canal introducido por preposición. Los emojis de ubicación y envío ya eran
puntuación.

- `envio rapido` (y "envíos muy rápidos"), `fast shipping`.
- `precio fijo`, `precio negociable`, `precio cerrado`, `no negociable`,
  `fixed price` (incluye "los precios no son negociables").
- `acepto ofertas` (y "no acepto", "admito"), `bloqueo ofertas`.
- `no hago cambios` (y "no cambio", "no acepto cambios"), `no trades`.
- `descuento por lote`.
- `solo recogida`: "solo" únicamente delante de recogida, recoger, envío,
  entrega o en mano; "solo cartucho" sigue siendo riesgo.

## c) Estado neutro o positivo

Cómo funciona el juego, sus idiomas y el papel de su propia caja. Solo en
singular para el papel: "lote de seis carátulas" es un lote de carátulas, no la
carátula de un juego, y sigue bloqueando. "Carátula falsa" también bloquea.

- Funcionamiento: `correctamente`, `perfectly`.
- Idiomas: `idioma`, `idiomas`, `multi`, `multiidioma`, `multilenguaje`,
  `textos`, `voces`, `subtitulos`, `disponibles`, `espanol`, `castellano`,
  `ingles`, `frances`, `italiano`, `aleman`, `portugues`, `language`,
  `languages`, `spanish`, `english`, `french`, `italian`, `german`.
- Papel y soporte del propio juego: `disco`, `cartucho` (3A-2, el equivalente
  en Switch del disco), `portada`, `caratula`, `folleto`, `mapa`, `libreto`,
  `instrucciones`. En singular: "lote de tres cartuchos" sigue bloqueando.
- Copia sellada (3A-2), como "precintado": `sellado`, `sellada`, `sellados`,
  `selladas`.
- `referencia a las fotos` (3A-2, `PHOTO_REFERENCE`): "ver fotos", "en la
  última foto", "imágenes"; se quita como frase. "Ver fotos del mando" sigue
  bloqueando por "mando".

## d) Formato

- `PlayStation N = psN`: "PlayStation 4" / "Play Station 4" se escriben "ps4"
  antes de quitar las plataformas de los juegos detectados.
- `(plataforma)`: un paréntesis que solo contiene la plataforma de los juegos
  detectados es ruido. Otra plataforma sigue bloqueando (multiplataforma es 3C).
- `inicial con punto`: no se corta la cláusula en ". " tras una mayúscula sola
  ("Crash Bandicoot N. Sane Trilogy"). Excepción: los numerales romanos I, V y X,
  porque "GTA V." sí termina frase.
- `abreviatura de título` (3B-1): tampoco se corta tras una abreviatura típica de
  títulos, como palabra entera y sin distinguir mayúsculas (`TITLE_ABBREVIATIONS`):
  Bros., Dr., Mr., Mrs., Jr., St., Vol., vs. y Lt. ("Super Smash Bros. Ultimate",
  "Brain Training del Dr. Kawashima", "30 in 1 Game Collection Vol. 2"). Siguen
  partiendo "Incluye GTA V. Mando incluido.", "Precio fijo. Envío rápido.",
  "Probado en el test. Envío rápido." y "Vendo Mario Kart 8 Deluxe. Dr. Mario
  también" (parte en "Deluxe." y no en "Dr."). Límite conocido: una frase que
  termina justo en una de esas abreviaturas no se parte. Tras una frase de
  contexto ("busco", "no incluye", "también vendo", "por separado") el punto
  siempre parte, con abreviatura o sin ella, para que el contexto no se trague
  la frase siguiente ("Busco Super Mario Bros. Mando roto" conserva el riesgo).
  Tampoco se une una frase siguiente con lectura propia: contexto, "incluye" o
  "contiene", "por separado" o riesgo ("Juego Super Mario Bros. Incluye funda
  rota" sigue leyendo "Incluye funda rota" aparte).
- `palabra.Palabra` (3B-1): un punto sin espacio entre una letra y una
  MAYÚSCULA es parte del título ("Gear.Club Unlimited 2"). Entre minúsculas sigue
  partiendo ("en español.estan probados.con manual" son tres cláusulas). Límite
  conocido: "Precio fijo.Envío rápido", sin espacio y con mayúscula, queda como
  una cláusula. Solo cambia el separador del lector de la lista; el de precios y
  cantidades de `assess_sale_terms` no cambia.

## Comparables (3A-2)

El filtro de comparables (`rule_based_comparable_filter.py`) y el residuo de
identidad (`candidate_identity.py`) reutilizan este léxico; no hay otro.
`COMPARABLE_LEXICON_CATEGORIES` enumera las entradas y un test
(`tests/unit/test_comparable_lexicon_categories.py`) exige que estén aquí.
Contra-ejemplos que siguen rechazando: "Regalo funda para Switch", "Incluye
funda de regalo", "Con protector de pantalla", "Funda original de Nintendo",
"Funda original para la consola", "Incluye un mando", la funda o el protector
en el TÍTULO, "versión japonesa" o "funciona salvo el modo online" tras el
nombre, y un título que termina en "Caja", "Cartucho" o "2".

## Comparables a)

Estado neutro en el residuo de identidad: lo que queda tras quitar los nombres
del juego no cuenta como identidad si es estado neutro (la categoría c).

- `NEUTRAL_STATE_WORDS`: las palabras de estado de NOISE_WORDS
  (`CONDITION_WORDS`: completo, buen estado, funciona, probado, precintado…) y
  `STATE_WORDS` (idiomas, papel, sellado). Es lo que admite el TÍTULO.
- `PACKAGING_WORDS`: caja, manual y el papel o soporte del juego. NO valen en
  el título, porque "X caja" o "X cartucho" puede ser toda la venta.
- `NOISE_WORDS | STATE_WORDS`: lo que admite una frase de la DESCRIPCIÓN que
  empieza por el nombre, igual que el lector de lotes (gramática, venta y c).
- `PHOTO_REFERENCE`: la referencia a las fotos se quita en los dos.

## Comparables b)

La caja o el envoltorio del propio juego, nombrados en la DESCRIPCIÓN, no son
otro producto (`OWN_PACKAGING`). Nunca seguidos de "de", "del" o "para", que
los convierten en accesorio. En el título siguen rechazando.

- `caja original`, `funda original`, `estuche original` (y "de origen").
- `en su funda`, `con su caja` (también estuche y "su propia").
- `protector para el polvo` (y "contra el", "del", "de"), `protector antipolvo`.

La misma lectura vale fuera de lote en "incluye X" sin nombre del juego
(`sale_terms.py`): "Incluye la caja original y el cartucho del juego" es ruido;
"Incluye el modo Funky" o "Incluye funda de regalo" siguen siendo contenido.

## Comparables c)

Un comparable sin caja o sin carátula, o solo con el soporte, vale menos y su
precio no debe contar: se rechaza con el léxico de riesgo de siempre.

- `CONDITION_RISK`: "solo cartucho", "solo disco", "sin caja", "sin carátula",
  "cartridge only", "no box"…
- `no incluye = sin`, `no viene con = sin` (`MISSING_PART`, también "no trae"):
  "No incluye la carátula" se lee "sin carátula". "No incluye DLC" no es riesgo.
- Las frases de contexto ("busco", "cambio por", "también vendo") no cuentan.

## Candidatos a título (3B-1)

`extract_title_candidates` (`src/domain/entities/title_candidates.py`) elige
qué títulos buscar fuera del catálogo. No decide nada: no convierte ningún
fragmento en ruido ni ningún lote en elegible. Lee los MISMOS fragmentos del
lector de la lista (`assess_sale_terms`), solo los `unknown_extra` e
`identity_conflict` que empiezan con marcador de lista ("- ", "• ", "* ",
"2. "), y los parte en "," y "+" (no en "&", "y" ni "and", que forman parte de
títulos; ";" ya cierra la cláusula). Cada elemento se normaliza: sin marcador,
precio ("15€", "(5 euros)", "20e"), plataforma (`PLATFORM_NAMES`, tras
`PLATFORM_SPELLING`; la marca sola sigue: "Nintendo Labo"), "videojuego" o
"vendo" al principio y palabras neutras al final (ruido y estado, salvo las de
lote: "Hasbro Family Fun Pack"). Se descarta si contiene un juego detectado,
riesgo (`CONDITION_RISK`), contexto (`CONTEXT`), "no incluido", "por separado",
si empieza por "incluye", "contiene", "edición" o "versión"
(`TITLE_REMARK_LEADS`), si solo quedan números o palabras neutras, si contiene
"juego(s)", "videojuego(s)" o "título(s)" (`TITLE_GAME_WORDS`), un conector de
frase (`TITLE_SENTENCE_WORDS`) o una palabra de estas categorías
(`TITLE_CANDIDATE_CATEGORIES`):

- `venta`: `compra`, `compras`, `descuento`, `descuentos`, `hago`, `lotes`,
  `navidad`, `perfil`, `precios`, `reservada`, `reservado`, `vendida`,
  `vendido`, `vendidos`.
- `logística`: `correos`, `envios`, `inpost`, `mensajeria`.
- `desgaste`: `aranazos`, `falsa`, `falso`, `golpes`, `marcas`, `rayas`,
  `senales`.
- `unidades`: `cajas`, `caratulas`, `cartuchos`, `discos`, `fundas`,
  `manuales` (en plural hablan de las copias del lote).
- `región y clasificación`: `clasificacion`, `espana`, `ntsc`, `pal`, `pegi`.
- `accesorios y otros productos`: `auriculares`, `cable`, `cables`, `carcasa`,
  `carcasas`, `cascos`, `figura`, `figuras`, `mando`, `mandos`, `muneca`,
  `placa`, `volante`, `volantes`.
- `funcionamiento`: `error`, `errores`, `falla`, `fallo`, `instalar`.

Límites conocidos: un título sin marcador de lista no sale (10 de los 289
títulos reales de R1); un título que contiene una plataforma la pierde ("Wii
Sports" -> "sports"); uno que contiene una de estas palabras no sale ("Juego de
Tronos"). Contra-ejemplos en `tests/unit/test_title_candidates.py`; medida
sobre R1 en `tests/fixtures/real_listings/README.md`.

## Alias de IGDB (3B-2)

Antes de guardar los nombres alternativos de un juego aprendido de IGDB,
`filter_aliases` (`src/infrastructure/catalogs/alias_filter.py`) descarta, en
este orden y guardando el motivo en `discarded_aliases`: los de 3 caracteres o
menos (`short`), los solo numéricos (`numeric`), los que son un nombre de
plataforma (`platform`, `PLATFORM_NAMES` tras `PLATFORM_SPELLING`), los iguales
a una palabra genérica (`generic`) y los que ya son nombre de otra identidad
(`collision`). La comparación es con el texto normalizado y por igualdad: "Sea
Quest Deluxe" se queda, "Deluxe" no. Palabras genéricas
(`GENERIC_ALIAS_WORDS`): `anniversary`, `anniversary edition`, `bundle`,
`classic`, `coleccion`, `collection`, `collectors edition`, `complete`,
`complete edition`, `definitive`, `definitive edition`, `deluxe`,
`deluxe edition`, `edicion`, `edition`, `game of the year`,
`game of the year edition`, `gold`, `gold edition`, `goty`, `goty edition`,
`hd`, `limited edition`, `pack`, `premium`, `premium edition`, `remaster`,
`remastered`, `special edition`, `standard`, `standard edition`, `trilogy`,
`ultimate`, `ultimate edition`.

## Tipos de alias de IGDB (3B-5)

Antes de las reglas del 3B-2, `screen_provider_aliases`
(`src/infrastructure/catalogs/alias_filter.py`) filtra cada nombre alternativo
por lo que IGDB dice de él (`alternative_names.comment`, el tipo de nombre). En
este orden, y con el motivo guardado en `discarded_aliases`:

1. `file_name`: el alias es un nombre de fichero (`.exe`, `.app`, `.apk`,
   `.dmg`, `.iso`, `.nsp`, `.xci`…), sea cual sea su tipo. Caso real:
   `MONOPOLY.exe`, `RiftApart.exe`, `bootstrapper.exe`.
2. `other_game`: el alias es el nombre o un alias de OTRO juego devuelto en la
   misma respuesta (sin contar la familia del propio juego: sus ediciones, DLC
   y ports, y el juego del que deriva). Caso real: `Call of Duty: Warzone` como
   alias de Call of Duty: Modern Warfare (2019).
3. `no_kind`: IGDB no da tipo. Regla por defecto: descartar (prudencia).
4. `name_kind`: el tipo no está en la lista de permitidos. Ejemplos:
   `working title`, `codename`, `beta title`, `japanese title - romanization`, `other`.
   Caso real: `Olympus` (nombre en clave de The Sims 4), `Project Z`.

Tipos permitidos (`ALLOWED_ALIAS_KINDS`, sin distinguir mayúsculas), los que
nombran ESTE juego para un comprador español: `abbreviation`, `acronym`,
`alternative spelling`, `alternative title` (3B-6), `stylized title`,
`spanish title`, `english title`, y además `spanish title - translated`,
`english title - translated` o `- localized`. Un alias permitido sigue
pasando por los filtros de longitud, palabra genérica, otro juego de la misma
respuesta y colisión.

Valores de `comment` VISTOS en respuestas reales (3B-6, sonda y primera pasada):
- Permitidos: `Abbreviation`, `Acronym`, `Alternative spelling`,
  `Alternative title`, `Stylized title`, `Spanish title`.
- Descartados (`name_kind`): `Working title`, `Common Name`, `Other`,
  `Windows Executable`, `Chinese title - simplified`, `Chinese title -
  traditional`, `Japanese title - original`, `Japanese title - romanization`,
  `Japanese title - translated`, `Japanese title - stylized`, `Korean title`,
  `Korean title - alternative`, `Korean title - romanization`, `Korean title -
  translated`, `Korean Acronym`, `Korean Alias`, `Russian title`, `Russian
  Title`, `Czech title`, `Polish title`, `French title`, `German title`,
  `Italian title`, `Dutch title`. Los títulos en alfabetos no latinos y los de
  otros idiomas siguen fuera.
- Sin comentario (`no_kind`): aparece en algunos alias.

SIN VERIFICAR: `english title` (y las variantes `- translated`/`- localized`)
no apareció todavía en una respuesta real. Si IGDB usa otra grafía para un tipo
permitido, ese alias se descarta como `name_kind` (lado seguro).

Límite conocido (3B-6): IGDB tipifica mal algunos nombres. Con el tipo
permitido se guardaron `Call of Duty: Warzone` en Modern Warfare (2019),
`Project Z` (nombre en clave) en Dragon Ball Z: Kakarot, `Assassin's Creed
Victory` en Syndicate y el título del juego de 2005 en el remaster de Astérix &
Obélix XXL 2. La regla `other_game` solo ve los juegos de la misma respuesta.
El 3B-7 lo cierra con la regla de texto siguiente.

### Regla de texto `new_words` (3B-7)

El tipo de IGDB no es fiable, así que después de los motivos anteriores decide el
TEXTO (`screen_new_words` e `introduces_new_words` en `alias_filter.py`). Un alias
se guarda solo si cada palabra suya (normalizada) es:

1. una palabra del nombre del juego (el canónico del registro o el de IGDB);
2. una palabra vacía (`the`, `of`, `and`, `de`, `la`, `y`…) o un signo;
3. un numeral igual a otro del nombre (`v` = `5` = `five`, `iv` = `4` = `iiii`);
4. la sigla de un tramo seguido de palabras del nombre, que puede saltarse las
   vacías y terminar en un numeral del nombre (`gta`, `tlou`, `ac`, `mgs5`);
5. palabras del nombre escritas juntas o separadas (`watchdogs`, `snipper clips`);
   las tildes, guiones y dos puntos ya desaparecen al normalizar.

Además debe traer al menos una palabra distintiva: palabras vacías y numerales
solos (`The V`) no nombran nada. Si no cumple, el motivo es `new_words`.

Excepción: los tipos `Spanish title` y `English title` (y sus variantes
`- translated`/`- localized`) no pasan por esta regla, porque las traducciones
son como escriben los usuarios en Wallapop; sí pasan por todas las demás.
`Alternative title` sigue permitido como tipo, pero sujeto a esta regla.

| Alias | Nombre del juego | Resultado |
|---|---|---|
| `GTA V` | Grand Theft Auto V | se guarda (sigla + numeral) |
| `Grand Theft Auto Five` | Grand Theft Auto V | se guarda (numeral) |
| `TLOU` | The Last of Us | se guarda (sigla con palabras vacías) |
| `Civilization VI` | Sid Meier's Civilization VI | se guarda (palabras del nombre) |
| `Los Sims 4` (`Spanish title`) | The Sims 4 | se guarda (traducción) |
| `Call of Duty: Warzone` | Call of Duty: Modern Warfare | `new_words` |
| `Project Z` | Dragon Ball Z: Kakarot | `new_words` |
| `Assassin's Creed Victory` | Assassin's Creed Syndicate | `new_words` |
| `Call of Duty 2019` | Call of Duty: Modern Warfare | `new_words` (2019 no está) |
| `Civ 6` | Sid Meier's Civilization VI | `new_words` (una palabra cortada no es sigla) |

Coste aceptado: se pierden alias buenos con palabras propias (`Killzone 4`,
`Formula One 2010`, `Back for Blood`, `Civ 6`). El juego se sigue encontrando
por su nombre.

Ambos aprendizajes usan los mismos filtros (`screen_learned_aliases` y después
`filter_aliases`): el de títulos de lote y, desde el 3B-7, el de anuncios de un
solo juego (B09).

### Alias que señalan a la saga (3B-8)

Después de `new_words`, `screen_learned_aliases` aplica dos reglas más, a todos
los tipos (también a las traducciones):

1. `drops_numeral`: un alias nunca quita un numeral del nombre (`V`, `5`, `2`…),
   en ninguna de sus formas equivalentes (`v` = `5` = `five`, o al final de una
   sigla: `mgs5`, `ppt2`). `Metal Gear Solid` para Metal Gear Solid V, `Los Sims`
   para The Sims 4 y también `The Phantom Pain` para Metal Gear Solid V: The
   Phantom Pain (quita la `V`) caen.
2. `series_prefix`: un alias que quita el subtítulo (lo que va detrás de `:` o
   ` - `), o que es la sigla de un tramo que lo deja fuera, solo se guarda si
   NINGÚN otro juego de la misma respuesta de IGDB (fuera de la familia del
   propio juego: sus ediciones, DLC y ports) ni del registro tiene un nombre o
   alias que empiece por él. Se compara el alias normalizado y, salvo en las
   traducciones, lo que sus palabras representan del nombre (`mgsv` → `metal gear
   solid v`). Un alias que solo comparte un numeral o palabras vacías con la
   cabeza del nombre no la nombra.

| Alias | Nombre del juego | Otro juego | Resultado |
|---|---|---|---|
| `Metal Gear Solid V`, `MGSV` | Metal Gear Solid V: The Phantom Pain | Metal Gear Solid V: Ground Zeroes | `series_prefix` |
| `MGSV: TPP` | Metal Gear Solid V: The Phantom Pain | Ground Zeroes | se guarda (mantiene el subtítulo) |
| `Snipperclips` | Snipperclips: Cut It Out, Together! | ninguno | se guarda |
| `Snipperclips` | Snipperclips: Cut It Out, Together! | Snipperclips Plus | `series_prefix` |
| `Metal Gear Solid` | Metal Gear Solid V | — | `drops_numeral` |
| `UFC 3`, `Civilization VI` | EA Sports UFC 3, Sid Meier's Civilization VI | — | se guardan (quitan un prefijo, no el número ni un subtítulo) |

En B09 (3B-8) la colisión con otro juego se comprueba sobre los alias YA
filtrados: un alias descartado no bloquea el aprendizaje; el nombre sigue
bloqueándolo.

### Numerales: una sola equivalencia (3B-9)

`domain/value_objects/numerals.py` decide qué es un numeral y cuándo dos son el
mismo: cifras, romanos de `i` a `xx` (y `iiii`, el 4 estilizado de "Black Ops
IIII"), palabras `one`…`twenty` y `uno`…`veinte`; y años: dos cifras = el año
19xx/20xx que acaba en ellas (`06` = `2006`, `17` = `2017`, nunca `06` = `2003`).
`zero` no es numeral. Lo usan:

- el detector aproximado: una coincidencia aproximada solo vale si los numerales
  del texto y del nombre son equivalentes (si uno tiene y el otro no, tampoco);
- el registro: dos nombres que solo cambian la forma de un numeral son el mismo
  nombre para el enlace con la semilla, KNOWN, nombre ocupado y la colisión de
  alias (`Black Ops III` = `Black Ops 3`; `Black Ops II` ≠ `Black Ops III`);
- el filtro de alias: `drops_numeral` y `new_words` (`EA FC 2024` ya no quita el
  `24` de `EA Sports FC 24`).

3B-10: la equivalencia BLOQUEA (nombre ocupado, colisión de alias, rechazo de
coincidencias aproximadas) y nunca CONFIRMA una identidad sin IGDB. KNOWN exige el
nombre IDÉNTICO tras la normalización ("mega man 10" no es KNOWN por "Mega Man X");
el enlace con la semilla por numeral equivalente solo pasa tras consultar IGDB y con
el guardia de plataformas (las de la semilla, subconjunto de las del candidato); si
no, AMBIGUOUS `name_taken`. Una coincidencia aproximada aceptada por numeral
equivalente sigue siendo FUZZY_MATCH: no es comparable ni resuelve el anuncio.

La coincidencia del título del lote con un juego sigue usando TODOS los nombres
de IGDB (también los descartados aquí): este filtro decide solo qué alias se
guardan para detectar el juego en anuncios futuros.

## Fuera de alcance (no tocado en 3A-1)

- Subtítulos en español y alias de títulos → 3B.
- Ediciones → 3E.
- "(sin carátula)", "no funciona" o "sin caja" por juego → 3D.
- Precio por juego "(5€)": sigue bloqueando (base de precio sin resolver).
- Multiplataforma → 3C.
- Filtro de comparables → 3A-2.
