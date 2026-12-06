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

## Fuera de alcance (no tocado en 3A-1)

- Subtítulos en español y alias de títulos → 3B.
- Ediciones → 3E.
- "(sin carátula)", "no funciona" o "sin caja" por juego → 3D.
- Precio por juego "(5€)": sigue bloqueando (base de precio sin resolver).
- Multiplataforma → 3C.
- Filtro de comparables → 3A-2.
