<img src="custom_components/sinac/brand/icon.png" alt="" width="96" align="right">

# Calidad del agua (SINAC) para Home Assistant

[![Validate](https://github.com/carlos-48/ha-sinac/actions/workflows/validate.yml/badge.svg)](https://github.com/carlos-48/ha-sinac/actions/workflows/validate.yml)
[![CI](https://github.com/carlos-48/ha-sinac/actions/workflows/ci.yml/badge.svg)](https://github.com/carlos-48/ha-sinac/actions/workflows/ci.yml)
[![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-blue)](LICENSE)

El último análisis oficial del agua del grifo de tu zona, en Home Assistant: si es apta
o no, cloro, dureza, pH, nitrato y más, siempre con su fecha. Para toda España.

> [!IMPORTANT]
> - **No es un sistema de alertas sanitarias.** Muchos análisis se publican semanas
>   después de tomar la muestra. Ante un aviso, sigue las indicaciones de tu
>   ayuntamiento.
> - Integración **no oficial**. Fuente de los datos: **SINAC** (Sistema de Información
>   Nacional de Agua de Consumo), Ministerio de Sanidad. El Ministerio no participa en
>   ella ni la avala.

> *English: unofficial Home Assistant integration with the official analyses of tap
> water in Spain, published by SINAC (Ministry of Health). It is not a health alert
> system. The UI is translated to English, Spanish and Catalan/Valencian.*

## Qué ofrece

| Entidad | Qué muestra |
| --- | --- |
| **Último análisis** | Apta, no apta u otra calificación, con su fecha, tipo y punto de muestreo |
| **Recomendación sanitaria** | Si hay una recomendación oficial para tu red, con el texto íntegro |
| **Fecha del último análisis** | |
| **Datos más recientes** | Fecha de la muestra más nueva: te dice de cuándo son los datos |
| **Cloro libre, pH, dureza, nitrato, conductividad, turbidez, *Escherichia coli*** | Último valor publicado, con la fecha de su muestra y el laboratorio |
| **Localidades abastecidas** | Para comprobar que la red es la tuya |
| **Última consulta a SINAC** | Cuándo se preguntó por última vez, aunque no hubiera nada nuevo |
| **Actualizar ahora** | Botón para consultar SINAC en ese momento |

Hay más entidades **desactivadas**, que puedes activar en el dispositivo: dureza en
grados franceses y alemanes, cloro combinado, sodio, sulfato, calcio, magnesio, plomo,
trihalometanos, PFAS, plaguicidas, radiactividad, gestor, origen del agua…

El atributo *límite legal* es el valor del [Real Decreto 3/2023](https://www.boe.es/buscar/act.php?id=BOE-A-2023-628).
Para ver los atributos, abre la entidad y usa el menú ⋮. El límite es orientativo: superar el de algunos parámetros, como el sulfato, no hace que el agua
sea no apta. No aparece si el límite depende del tratamiento, del origen del agua o de
la fecha, como en el plomo.

<!-- ha-marketplace:exclude-start -->
## Instalación

Necesitas Home Assistant 2026.12 o posterior.

[![Abrir en tu Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=carlos-48&repository=ha-sinac&category=integration)

1. Ve a **Ajustes → Marketplace** y busca **SINAC**, o pulsa el botón de arriba.
2. Instala **Calidad del agua (SINAC)**. Se abre directamente su configuración.

Si no aparece en el buscador, usa **Añadir desde enlace** y escribe
`carlos-48/ha-sinac` (tipo **Integración**).
<!-- ha-marketplace:exclude-end -->

## Configuración

1. **Ajustes → Dispositivos y servicios → Añadir integración → Calidad del agua (SINAC)**.
2. Elige comunidad autónoma, provincia, municipio y **red de agua**.
3. Espera a los primeros datos: SINAC tarda de unos segundos a **más de tres minutos**,
   según la red. Mientras tanto, los sensores aparecen como desconocidos.

Puedes añadir varias redes. Para cambiar de red, **⋮ → Reconfigurar**: se conservan las
entidades, y sus estadísticas se sustituyen por las de la red nueva.

### Histórico

En las **estadísticas** de Home Assistant, cada análisis está en el día en que se tomó la
muestra, aunque SINAC lo publique días o semanas después. Si hubo varias muestras el mismo
día, verás la media, el mínimo y el máximo.

La primera vez se descargan también los análisis anteriores que SINAC lista para tu red,
unos 25 como mucho. Según la red, son de los últimos meses o de varios años. Va en segundo
plano y tarda unos minutos, porque los pide de uno en uno. Después solo se descargan los
nuevos. Los sensores que actives más tarde también tendrán el histórico.

El **historial** de la entidad es distinto: muestra cuándo cambió el valor en tu Home
Assistant, es decir, cuándo se publicó.

## Recibir un aviso

[![Importar la plantilla](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fcarlos-48%2Fha-sinac%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fsinac%2Faviso_agua.yaml)

La plantilla te avisa cuando SINAC publica una recomendación sanitaria para tu red o
cuando el último análisis pasa a ser no apto. Llegará con el mismo retraso que los datos.

## Panel con gráficos

[![Panel de calidad del agua](docs/images/panel.png)](docs/panel.md)

<table>
  <tr>
    <td valign="top"><img src="docs/images/movil-resumen.jpg" alt="Último análisis, recomendación sanitaria y lo más cerca de su límite" width="250"></td>
    <td valign="top"><img src="docs/images/movil-principal.jpg" alt="Cloro libre y pH" width="250"></td>
    <td valign="top"><img src="docs/images/movil-sales.jpg" alt="Sales y minerales" width="250"></td>
  </tr>
</table>

*En el móvil, con los análisis anteriores ya descargados.*

El código y las instrucciones paso a paso están en
**[Panel de calidad del agua](docs/panel.md)**. Se prepara solo con tus entidades.

## Preguntas frecuentes

### ¿Cuál es mi red?

Elige la que lleve el nombre de tu localidad o barrio. Las de clubes, hospitales o
urbanizaciones solo sirven a ese sitio. Después mira **Localidades abastecidas**. Si
dudas, pregunta a tu ayuntamiento o a tu compañía: la norma les obliga a publicar en su
web el nombre de la red en SINAC.

### ¿Por qué los datos son de hace semanas?

Es lo que tardan los laboratorios y las compañías en publicarlos. Además, no todos los
parámetros se analizan a la vez: la dureza o los metales pueden ser de hace meses. Cada
sensor lleva la fecha de su muestra. Los valores de más de dos años aparecen como
desconocidos.

### ¿Qué significa «no apta»?

Que una muestra, tomada un día en un punto de la red, no cumplió la norma. La integración
solo muestra la calificación oficial; nunca la calcula. Qué hacer lo dice la autoridad
sanitaria: mira **Recomendación sanitaria** y consulta a tu ayuntamiento.

### El cloro libre marca 0

En algunas zonas es normal. En Madrid, por ejemplo,
[se desinfecta con cloraminas](https://madrid.es/portales/munimadrid/es/Inicio/Servicios-sociales-y-salud/Salud/Control-de-Alimentos-y-Aguas-de-consumo-humano?idCapitulo=4557473&vgnextchannel=0815c8eb248fe410VgnVCM1000000b205a0aRCRD&vgnextfmt=default&vgnextoid=c298057a360e1110VgnVCM1000000b205a0aRCRD):
activa el sensor **Cloro combinado**.

### ¿Un valor bajo de plaguicidas o PFAS significa que los hay?

No siempre. Cuando no encuentran nada, algunos laboratorios publican 0 y otros el valor
más pequeño que pueden medir, por ejemplo 0,0015. SINAC no los distingue.

### ¿Qué dureza pongo en el lavavajillas o el descalcificador?

Activa **Dureza (grados franceses)** o **Dureza (grados alemanes)**, según lo que pida el
manual.

### ¿Es el agua que sale de mi grifo?

Es la de la red pública. Las tuberías y depósitos de tu edificio pueden cambiarla.

### ¿Y el País Vasco?

Tiene su propio sistema (EKUIS) y sus análisis llegan a SINAC con mucho retraso: cerca de
un año en la red que hemos comprobado.

### ¿Cada cuánto se actualiza?

Una vez al día, o cada tres días si tu red es de las lentas. Más a menudo no aportaría
nada y cargaría un servicio público. Con el botón **Actualizar ahora** puedes adelantar
la consulta, con 10 minutos entre una y otra; en las redes lentas, los datos tardan unos
minutos en aparecer. Si SINAC falla, se conservan los últimos datos y se
reintenta solo.

## Privacidad

No hay cuenta ni contraseña. Tu Home Assistant pregunta directamente a SINAC por la red
que has elegido, y a nadie más. Los diagnósticos no incluyen tu municipio ni tu red.

## Licencia

[MIT](LICENSE). Los datos son de SINAC, Ministerio de Sanidad. La fecha de cada dato está
en sus atributos. Usa la librería [`sinac-py`](https://github.com/carlos-48/sinac-py).
