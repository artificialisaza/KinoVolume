# KinoVolume, paso a paso

Una película es una pila de imágenes. Ponlas una detrás de otra y obtienes un bloque: ancho, alto
y tiempo. KinoVolume corta ese bloque, lo abre y te deja darle la vuelta. Tus películas nunca se
modifican.

Esta guía es sobre hacer volúmenes e imágenes. Para encontrar planos, poner palabras en las
películas y compararlas, está la [guía del Laboratorio](lab.md).

## En cinco minutos

1. Elige “Abrir película…”, o suelta una película en la ventana.
2. Elige una parte corta con las dos marcas rojas debajo de la imagen. Para empezar va bien un
   plano de 5 a 20 segundos.
3. Elige qué hacer a la izquierda. “Cuboide hueco” es el exterior del bloque.
4. Pulsa “Generar”. El resultado se abre solo.
5. Gíralo con el ratón. Si te gusta, pulsa “Guardar resultado”.

[Llévame por los primeros pasos con una película de ejemplo](#show-first-steps)

## La ventana

![La ventana principal](../pictures/es/window.png)

1. Tu película, y cuánto dura y qué tamaño tiene.
2. Qué se hace con la película: uno de siete tipos. Debajo están sus ajustes.
3. “Generar” lo hace. “Añadir a la cola” lo hace después, en segundo plano.
4. Los cuatro lugares: “Preparar” muestra la película y por dónde se corta, “Vista 2D” y
   “Vista 3D” muestran el resultado, y “Laboratorio” es para estudiar.
5. La película. Los marcos y puntos que hay sobre ella se pueden arrastrar.
6. La parte que se usa, de Entrada a Salida.
7. Reproducir, ir al siguiente corte, poner Entrada y Salida.

Arriba a la derecha están “Resultados”, con todo lo que hiciste, “Guardar resultado”, “Exportar” para
llevártelo, y el engranaje con los [ajustes](#ajustes). Ahí también está el idioma.

Una “i” pequeña al lado de un título explica lo que hay debajo. Al final de esta guía está la lista de
[todos los menús](#los-menús), por si buscas algo.

### Elegir una parte de la película

Todo empieza con una buena parte. Reproduce con la barra espaciadora, avanza fotograma a fotograma
con las flechas, y pon el comienzo con `I` y el final con `O`. Los botones con una línea y una
flecha van al corte anterior o al siguiente. El altavoz pequeño deja oír la película mientras
avanza. Un doble clic entre dos cortes toma el plano entero.

“Paso” toma solo un fotograma de cada dos, tres o diez. Así las partes largas quedan más pequeñas y
más rápidas.

## Los siete tipos

![El mismo baile en siete tipos](../pictures/es/modes.png)

| Tipo | Qué obtienes | Bueno para |
| --- | --- | --- |
| “Cuboide hueco” | El exterior del bloque: lo que pasa en el borde de la imagen | Rodear una escena; modelos de papel |
| “Cuboide relleno” | El bloque con todas las imágenes, una detrás de otra | Entrar en una escena; solo lo que se mueve |
| “Cilindro” | Un tubo: un círculo de la imagen a través del tiempo | Una forma sencilla para imprimir y doblar |
| “Anillos” | Un disco, como los anillos de un árbol: el comienzo está en el centro | Una película entera en una imagen |
| “Rebanada” | Una línea de la imagen a través del tiempo | Ritmo, movimientos de cámara, gente que pasa |
| “Slit-scan” | Un corte inclinado: cada lugar muestra otro momento | Cuerpos y lugares que se curvan |
| “Slit-tear” | Las líneas que tú dibujas, a través del tiempo | Un detalle, o un recorrido |

### Hueco o relleno

“Cuboide hueco” lleva el borde de la imagen a través del tiempo: seis caras, ligero y rápido, y
bueno para modelos de papel. “Cuboide relleno” conserva cada imagen, así que puedes mirar adentro.
Necesita mucho más espacio en el disco; la línea encima de “Generar” dice cuánto.

Para usar solo una parte de la imagen, arrastra su marco rojo hacia adentro, o escribe números en
“Área”.

### Recortar algo

Con “Cuboide relleno” puedes quitar el fondo antes de hacer el volumen. Abre “Recortar
algo” a la izquierda:

- “Color clave”: desaparece todo lo que tenga un color.
- “Contornos”: rápido, encuentra bordes claros.
- “Segmentación con IA”: encuentra sola la figura principal. La primera vez descarga un modelo
  pequeño de internet.

Mira primero un fotograma con “Probar la máscara”. Si solo quieres que se vean partes de una
figura, muchas veces no necesitas nada de esto: mira [Solo lo que se mueve](#solo-lo-que-se-mueve).

### Rebanadas que se cruzan

En “Rebanada”, marca “Ortogonal” para cortar dos veces, de pie y acostada. En 3D las dos imágenes se
cruzan, y la tira de abajo pone fotogramas enteros de la película en el lugar que les corresponde.
Un clic en la tira añade uno.

## Mirar un volumen

![La vista 3D](../pictures/es/volume.png)

| Para | Haz esto |
| --- | --- |
| Girarlo | Arrastra, o desplaza con dos dedos |
| Acercarte | Rueda del ratón, o pellizca |
| Moverlo a un lado | Mantén Shift y arrastra |
| Inclinarlo | Mantén ⌘ y arrastra |
| Mirar un punto | Haz doble clic ahí |
| Verlo de frente, por detrás, izquierda, derecha, arriba, abajo | `1` `2` `3` `4` `5` `6` |
| Verlo todo | `F` |

La barra encima del volumen tiene lo que haces con él:

| Botón | Qué hace |
| --- | --- |
| “Vistas” | Lados fijos, como de frente y desde arriba, y cómo gira el ratón |
| “Encajar” | Hace que se vea todo |
| “Girar” | Da vueltas al volumen solo |
| “Corte” | Lo abre a lo largo de un plano, como con un cuchillo |
| “Recorrido” | Manda un fotograma a través de él, mira [Recorrer el tiempo](#recorrer-el-tiempo) |
| “Movimientos de cámara” | Prepara un video, mira [Un video](#un-video) |
| “Sonido” | Pone al lado el sonido de la película |
| “Imagen”, “Grabar” | Guardan lo que ves como imagen, o lo que haces como video |
| “Aspecto y tiempo” | Muestra u oculta el panel de la derecha |

El panel de la derecha tiene cómo se ve. En la parte “Aspecto”:

- “Mostrar” elige qué queda visible, mira [Solo lo que se mueve](#solo-lo-que-se-mueve).
- “Opacidad” hace transparentes los fotogramas, y “Mezcla” es cómo se combinan.
- “Fondo” es lo que hay detrás del volumen.

En la parte “Tiempo”:

- “Forma” es la línea a lo largo de la cual están los fotogramas, mira
  [Doblar el tiempo](#doblar-el-tiempo).
- “Fotogramas” es cuántas imágenes del volumen se muestran. Más lo hacen más denso y más lento.
- “Separación” las aleja unas de otras.

Nada de esto cambia el resultado, solo cómo lo ves.

### Solo lo que se mueve

“Mostrar” elige qué partes de las imágenes ves. El resto es transparente, así que las personas se
vuelven cintas y las paredes desaparecen. No hay que generar nada de nuevo.

- “Lo que se mueve”: partes que unos fotogramas después están en otro lugar.
- “Lo que está quieto”: lo contrario, la habitación sin las personas.
- “Lo que destaca”: partes que son distintas del fondo.
- “Partes claras”, “Partes oscuras”, “Colores intensos”: por luz y color.

“Desde” dice qué tan fuerte tiene que ser. “Más…” tiene ajustes más finos, como “Ignorar el
movimiento de la cámara”.

### Doblar el tiempo

En un volumen relleno los fotogramas están en una fila recta. “Forma”, en la parte “Tiempo” al lado
del volumen, los pone a lo largo de otra línea:

![Seis líneas de tiempo](../pictures/es/shapes.png)

- “Arco”: el tiempo gira hacia un lado. Con 360° el final se encuentra con el principio, una rueda.
- “Torsión”: los fotogramas giran como un sacacorchos.
- “Escalera de caracol”: el tiempo da vueltas y sube.
- “Caracol”: el tiempo da vueltas, y la película empieza en el centro.
- “Onda”: el tiempo oscila de un lado a otro.
- “Línea dibujada”: abre “Más…” y dibújala con el ratón.

“Curva” dice cuánto. “Más…” también tiene “Girar hacia arriba” y “En sentido contrario”. Más
“Fotogramas” hacen más densa la línea. “Separación” alarga la línea y da más espacio a los
fotogramas. El recorrido sigue la línea, y también los archivos 3D, Blender y la impresora 3D. En un
video, el movimiento preparado “Enrollar” dobla el volumen recto hasta su forma.

### Recorrer el tiempo

El recorrido manda un fotograma a través del volumen, un poco como en un hospital. Es el botón
“Recorrido”, encima del volumen. Arrastra el fotograma, o pulsa la barra espaciadora. “Foco de luz”
hace tenues los demás fotogramas, “Construir” deja crecer el volumen, “Estela” deja una cola detrás
del fotograma.

### Escuchar la película

Un extra que está apagado hasta que lo pidas. El botón “Sonido”, encima del volumen, pone el sonido
de la película junto al volumen. El sonido de un momento está al lado del fotograma de ese momento,
también cuando el tiempo está doblado.

![Los tonos de una película junto a su volumen](../pictures/es/sound.png)

- “Tonos” es una imagen de todo lo que suena: los tonos graves cerca del volumen, los agudos más
  lejos. Las voces son líneas apiladas, la música son escalones, el ruido es una nube.
- “Sonoridad” es una onda: ancha donde suena fuerte, roja donde el sonido es grave, azul donde es
  agudo.
- “Dónde:” lo pone en el suelo, de pie a un lado, encima o debajo. Si no lo ves, elige otro lugar,
  o pulsa `F` para que todo quede a la vista.
- “Atenuar silencio:” hace desaparecer los fotogramas donde la película calla. Solo lo tienen los
  volúmenes rellenos.

Durante un recorrido, una línea muestra qué momento estás viendo. El sonido sale en las imágenes y
los videos que haces aquí, como algo para mirar: los videos no tienen pista de sonido. No está en los
archivos 3D, ni en Blender, ni en las impresiones 3D, pero los fotogramas atenuados sí están en los
archivos 3D y en Blender.

### Aspectos

“Elegir o guardar…”, en la parte “Aspecto” al lado del volumen, cambia cómo se muestra un volumen,
todo de una vez: cámara, fondo, opacidad y lo que queda visible. “Guardar este aspecto…” conserva el
tuyo, para cualquier otra película. “El mismo aspecto para todos los volúmenes” sirve para comparar.

Cada resultado vuelve como lo dejaste.

## Llévatelo

Todo lo que sacas de una vista va a la carpeta “Captures”, al lado de tus resultados, o a la carpeta
que elijas en los ajustes.

### Una imagen

“Imagen”, encima del volumen, guarda lo que ves. “Fondo”, en la parte “Aspecto”, cambia lo que hay
detrás del volumen: un color, nada (“Transparente”) o un degradado. Con “Dos colores…” haces el
tuyo. Para imprimir, los ajustes tienen un tamaño mayor.

### Un video

- “Grabar” graba lo que haces, hasta que lo vuelves a pulsar.
- “Movimientos de cámara” prepara un video: elige un movimiento ya hecho, como “Plato giratorio” o
  “Volar por el tiempo”, o pon tus propios fotogramas clave. “Crear video…” lo dibuja después imagen
  por imagen, hasta 4K. Los fotogramas PNG pueden tener fondo transparente.

### Otros programas 3D

Al lado de cada resultado con caras hay un archivo 3D, GLB u OBJ. En el menú “Exportar”,
“Archivo 3D de esta vista…” guarda un volumen relleno tal como se muestra, y “Para Blender…” se lleva también
el movimiento de cámara.

### Un objeto

- En papel: “Modelo de papel (PDF)…”, en el menú “Exportar”, hace una hoja para recortar y doblar,
  con “Cuboide hueco” y “Cilindro”.
- Con una impresora 3D: “Para imprimir en 3D…”, en el menú “Exportar”, convierte lo que se mueve en
  un volumen relleno en un solo cuerpo sólido, sobre un piso que lo sostiene.

## Conservar, deshacer, seguir

### Tú decides qué resultados se quedan

Haces diez volúmenes para encontrar uno bueno. Por eso un resultado nuevo no se guarda hasta que
pulsas “Guardar resultado”. Al cerrar la app, te pregunta por los demás; los que no quieres van a
la Papelera, y de ahí se pueden recuperar.

“Resultados”, arriba a la derecha, lista todos los de esta sesión. Haz clic en uno para volver a él.
Así puede haber varios abiertos al mismo tiempo, y “Usar sus ajustes” trae de vuelta cómo se hizo.

Si prefieres guardarlo todo, o que te pregunte antes de cada resultado nuevo, abre los
ajustes, elige “Guardar” y luego “Resultados sin guardar”.

### Deshacer y preajustes

⌘Z deshace los cambios de ajustes, uno tras otro. Los “Preajustes” son ajustes con un nombre.
“Guardar estos ajustes…” añade los tuyos.

### Sesiones

“Guardar sesión”, en el menú “Archivo”, mantiene juntos la película, los ajustes, los resultados y
el proyecto del Laboratorio. Es una lista pequeña, no una copia. Sin ella, la primera página
también te ofrece seguir donde estabas.

## Muchas películas a la vez

- “Añadir a la cola” pone en fila lo que está ajustado ahora. Puedes seguir trabajando, también con
  otra película.
- “Muchas películas…” hace el mismo volumen de cada película de una lista: de la película entera, del
  mismo tiempo, de la misma parte, de cada plano, o de cada tramo que tiene cierta palabra en el
  Laboratorio. Los planos y las palabras están detrás del botón “Del Laboratorio”.
- “Hoja de comparación…”, en el menú “Exportar”, los pone en una página. “Una escala para todos”
  muestra un segundo igual de largo en cada película; “Todos igual de largos” pone el medio de uno
  debajo del medio del otro.

## Ajustes

“Ajustes…” está detrás del engranaje de arriba a la derecha, en la primera página, en el menú de la
app (⌘,) y en el menú “Proyecto” del Laboratorio. Lo que eliges vale de inmediato.

| Página | Qué hay |
| --- | --- |
| “General” | El idioma, y si la app empieza con la primera página o con lo que estaba abierto la última vez |
| “Guardar” | Las carpetas de los resultados y de las imágenes y videos, qué pasa con los resultados que no guardaste, los tipos de archivo |
| “Vista 3D” | El aspecto con el que empieza un volumen nuevo, su calidad, el tamaño de las imágenes que guardas, cómo acerca el ratón |
| “Video” | Con qué empieza “Crear video” |
| “Laboratorio” | Si una película nueva se analiza sola |
| “Almacenamiento” | Lo que la app guarda en este computador, cuánto ocupa, y botones para eliminarlo |

![La página “Vista 3D” de los ajustes](../pictures/es/settings.png)

Para cambiar el idioma, elígelo en la primera página o en “General”. La app se abre de nuevo, y
vuelve lo que estaba abierto. [Muéstrame los ajustes](#show-settings)

“Como al principio” deshace todo menos el idioma y las carpetas.

## Los menús

Todo lo que el programa puede hacer está también en los menús. Una línea gris dice por qué no se puede
usar, si dejas el ratón encima.

| Menú | Qué hay |
| --- | --- |
| Archivo | Películas y sesiones: abrir, guardar, seguir |
| Edición | Deshacer, preajustes y ajustes |
| Ver | Los cuatro lugares, los lados de un volumen y su tamaño |
| Crear | Los siete tipos, y los botones que los hacen |
| Resultado | Guardarlo, mirar adentro y llevártelo |
| Laboratorio | Las cinco páginas, el proyecto, el análisis y la exportación |
| Ayuda | Los primeros pasos, las dos guías y las teclas |

Mientras el Laboratorio está abierto, deshacer y rehacer actúan sobre su proyecto.

También puedes trabajar sin el ratón. Tab va al siguiente control y lo rodea con una línea clara. La
barra espaciadora lo pulsa, y las flechas eligen dentro de un grupo, como los siete tipos.

Si en un Mac Tab se salta los botones, activa la navegación con teclado en los ajustes de
teclado del Mac.

## Si algo no funciona

| Qué ves | Qué hacer |
| --- | --- |
| Tarda mucho, o se llena el disco | Toma una parte más corta, un “Paso” mayor, un marco más pequeño, o “Cuboide hueco” |
| El volumen gira despacio | Menos “Fotogramas”, o menos “Calidad” |
| La app habla el idioma equivocado | Abajo en la primera página están los dos idiomas |
| Es solo un bloque negro | Baja la “Opacidad”, o elige “Lo que se mueve” o “Partes claras” en “Mostrar” |
| La imagen está al revés | Visto de frente, un volumen relleno es como un espejo. Pulsa `2` para verlo por detrás |
| Se movió una película | La app la busca al lado de los resultados y después te pregunta |
| La app se detuvo | No se pierde nada: ábrela de nuevo, y los resultados sin guardar están en la lista |

“Abrir la carpeta de registros”, en el menú “Ayuda”, muestra las notas que la app escribe sobre los
errores. Le ayudan a quien tenga que averiguar qué pasó.
