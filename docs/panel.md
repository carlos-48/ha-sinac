# Panel de calidad del agua

Un panel con el resumen de tu agua, lo que está más cerca de su límite legal y un gráfico
de cada parámetro. No hay que escribir nada a mano: una plantilla prepara el código con
**tus** entidades y solo con los parámetros que publica tu red.

![Resumen y parámetros principales](images/panel.png)

![Gráficos de los demás parámetros](images/panel-parametros.png)

*En el ordenador, con una red de Madrid y solo el último análisis.*

<table>
  <tr>
    <td valign="top"><img src="images/movil-resumen.jpg" alt="Último análisis, recomendación sanitaria y lo más cerca de su límite" width="250"></td>
    <td valign="top"><img src="images/movil-principal.jpg" alt="Cloro libre y pH" width="250"></td>
    <td valign="top"><img src="images/movil-sales.jpg" alt="Sales y minerales" width="250"></td>
  </tr>
</table>

*En el móvil, con los análisis anteriores ya descargados.*

<details>
<summary>Ver el resto de secciones en el móvil</summary>

<table>
  <tr>
    <td valign="top"><img src="images/movil-principal-2.jpg" alt="Sulfato y conductividad" width="250"></td>
    <td valign="top"><img src="images/movil-bacterias.jpg" alt="Bacterias y virus" width="250"></td>
    <td valign="top"><img src="images/movil-aspecto.jpg" alt="Aspecto, olor, sabor y desinfección" width="250"></td>
  </tr>
  <tr>
    <td valign="top"><img src="images/movil-materia-organica.jpg" alt="Nitrógeno, materia orgánica y metales" width="250"></td>
    <td valign="top"><img src="images/movil-plaguicidas.jpg" alt="Plaguicidas, PFAS e industriales" width="250"></td>
    <td valign="top"><img src="images/movil-radiactividad.jpg" alt="Radiactividad" width="250"></td>
  </tr>
</table>

</details>

## Antes de empezar

- **Calidad del agua (SINAC)** 2026.12.3 o posterior, ya configurada y **con datos**: el
  sensor **Último análisis** no debe estar en desconocido.
- La tarjeta **apexcharts-card**: búscala en **Ajustes → Marketplace** e instálala.
  Probado con la versión 3.2.0. Después recarga la página del navegador.
- Un ordenador: copiar el código desde el móvil es incómodo.

## Paso 1. Activa los sensores que quieras ver

La mayoría vienen desactivados. Para activarlos todos a la vez:

1. Ve a **Ajustes → Dispositivos y servicios → Entidades**.
2. En **Filtros**, elige la integración **Calidad del agua (SINAC)**.
3. Pulsa el botón de selección, a la derecha de **Filtros**, y marca la casilla de la
   cabecera para seleccionarlas todas.
4. Menú **⋮ → Habilitar seleccionadas → Habilitar**.
5. Espera un minuto.

Si solo quieres algunos, activa esos: el panel usa los que encuentre.

## Paso 2. Genera el código

1. Abre [`panel.jinja`](panel.jinja) y pulsa el botón de copiar (**Copy raw file**).
2. En Home Assistant, ve a **Ajustes → Herramientas → Plantilla**.
3. Borra lo que haya en el **Editor de plantillas** y pega lo que has copiado.
4. En **Resultado** aparece un texto largo que empieza por `{"views":`. Haz **triple clic**
   sobre él para seleccionarlo entero y cópialo.

## Paso 3. Crea el panel

1. Ve a **Ajustes → Paneles de control → Añadir panel de control → Nuevo panel de control
   desde cero**. Ponle un título, por ejemplo *Agua del grifo*, y pulsa **Crear**.
2. Abre el panel nuevo desde la barra lateral y pulsa el lápiz.
3. Menú **⋮ → Editor de configuración en bruto**.
4. Borra lo que haya, pega el código y pulsa **Guardar**.

> [!WARNING]
> Haz el paso 3 solo en un panel **nuevo**: sustituye todo su contenido. Si quieres
> añadirlo a uno que ya usas, sigue el apartado siguiente.

## Añadirlo como vista a un panel que ya tienes

1. En el paso 2, después de pegar la plantilla, cambia `solo_vista = false` por
   `solo_vista = true`. El resultado empezará por `{"title":`. Cópialo.
2. Abre tu panel, pulsa el lápiz y después el **+** que hay junto a las vistas.
3. Menú **⋮ → Editar en YAML**, borra lo que haya, pega el código y pulsa **Guardar**.

## Cambiarlo a tu gusto

- **Varias redes:** cambia `red = 0` por `red = 1` para la segunda, `2` para la tercera, etc.
- **Secciones:** en la lista `grupos` de la plantilla están el título, el icono, el color y
  los códigos de cada sección. El código de un parámetro está en su atributo **Código
  SINAC**. La dureza en grados franceses es `065f` y en alemanes, `065d`.
- **Periodo:** los gráficos muestran un año. Cambia `12month` en la plantilla por otro, por
  ejemplo `36month`.
- También puedes editar las tarjetas en el panel, como cualquier otra.

## Preguntas frecuentes

### ¿Por qué los gráficos están casi vacíos?

Los análisis anteriores se descargan la primera vez, en segundo plano: espera unos 10
minutos y recarga la página. No todos los análisis miden todos los parámetros, así que
algunos tendrán pocos puntos. Si los de tu red son más antiguos, amplía el periodo.

### ¿Qué fecha tiene cada valor?

La del día en que se tomó la muestra. Como SINAC publica los análisis días o semanas
después, los últimos días del gráfico pueden cambiar cuando llegue uno nuevo.

### ¿Qué es la línea roja?

El límite del Real Decreto 3/2023. Es orientativo: superar el de algunos parámetros no hace
que el agua sea no apta. No aparece si no hay un límite único, como en el plomo.

### He activado más sensores o he cambiado de red

El panel no cambia solo. Repite los pasos 2 y 3.

### Sale «Custom element doesn't exist: apexcharts-card»

Falta la tarjeta o el navegador no la ha cargado. Instálala y recarga la página.

### El resultado es un error o faltan gráficos

Comprueba que tienes la versión 2026.12.3 o posterior y que **Último análisis** tiene
datos. Los parámetros en desconocido no se incluyen. Si sigue igual,
[abre una incidencia](https://github.com/carlos-48/ha-sinac/issues).
