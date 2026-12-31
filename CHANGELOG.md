# Changelog

Versions use calendar versioning `YEAR.MONTH.PATCH` (for example `2026.12.0`,
then `2026.12.1` for later fixes in the same month).

## [2026.12.5] - 2026-12-31

### Español

- Los sensores usan el análisis más nuevo aunque SINAC no haya actualizado el último valor
  en la ficha de la red. Pasaba sobre todo con la **dureza**, que podía ser de hacía meses.
- Corregido: en esos casos, el gráfico tenía un escalón falso desde la versión 2026.12.4.
  Se arregla solo al actualizar.

### English

- The sensors use the newest analysis even if SINAC has not updated the last value in the
  report of the network. It happened mostly with the **hardness**, which could be months
  old.
- Fixed: in those cases, the chart had a false step since version 2026.12.4. It is
  corrected when you update.

## [2026.12.4] - 2026-12-31

### Español

- **Cada análisis, en el día de su muestra:** en los gráficos de estadísticas, los análisis
  nuevos aparecían en la fecha en que SINAC los publica. Ahora aparecen en la fecha de la
  muestra, y se corrigen los días anotados mientras tanto con el valor antiguo.
- Se descargan todos los análisis nuevos de la lista, no solo el último valor de cada
  parámetro. Así no se pierden los intermedios ni los que se publican tarde.

### English

- **Every analysis on the day of its sample:** in the statistics charts, new analyses
  appeared on the date when SINAC publishes them. Now they appear on the date of the
  sample, and the days recorded meanwhile with the old value are corrected.
- All the new analyses of the list are downloaded, not only the last value of every
  parameter, so the ones in between and the ones published late are not lost.

## [2026.12.3] - 2026-12-31

### Español

- **Histórico para los gráficos:** la primera vez se descargan también los análisis
  anteriores que SINAC lista para tu red y se guardan en las estadísticas con la fecha de
  su muestra. Funciona en segundo plano, tarda unos minutos y solo se hace una vez. Si
  ya tenías la integración, se descargan al actualizar.
- Al cambiar de red con **Reconfigurar**, las estadísticas de la red anterior se borran para
  no mezclarlas con las de la nueva.

### English

- **History for the charts:** the first time, the previous analyses that SINAC lists for
  your network are also downloaded and added to the statistics with the date of their
  sample. It works in the background, takes a few minutes and is done only once. If you
  already had the integration, they are downloaded when you update.
- When you choose another network with **Reconfigure**, the statistics of the old one are
  deleted, so they are not mixed with the new ones.

## [2026.12.2] - 2026-12-31

### Español

- Corregido: los valores muy pequeños, que SINAC publica como `1.0E-4`, aparecían como
  desconocidos.
- Cada parámetro muestra su código oficial en el atributo **Código SINAC**, útil en
  plantillas y paneles porque no depende del idioma ni del nombre de la entidad.

### English

- Fixed: very small values, which SINAC publishes as `1.0E-4`, were shown as unknown.
- Every parameter shows its official code in the **SINAC code** attribute, useful in
  templates and dashboards because it does not depend on the language or the entity name.

## [2026.12.1] - 2026-12-31

### Español

- Nuevo botón **Actualizar ahora**, para consultar SINAC sin esperar a la siguiente
  consulta automática. Funciona en segundo plano y deja 10 minutos entre consultas.
- Nuevo sensor **Datos más recientes**: la fecha de la muestra más nueva que ha
  publicado SINAC para tu red, para saber si los datos son de hace 3 días o de hace 14.

### English

- New **Update now** button, to ask SINAC without waiting for the next automatic
  check. It works in the background and leaves 10 minutes between requests.
- New **Newest data** sensor: the date of the newest sample that SINAC has published
  for your network, to know whether the data are 3 or 14 days old.

## [2026.12.0] - 2026-12-31

### Español

Primera versión.

- Último análisis oficial de tu red de agua (apta o no apta), con su fecha, su tipo y
  el punto de muestreo, y la recomendación sanitaria si la hay.
- Cloro libre, pH, dureza, nitrato, conductividad, turbidez y *Escherichia coli*.
  Otros parámetros (sodio, plomo, PFAS, trihalometanos…) desactivados de serie.
- Alta y cambio de red desde la interfaz, en español, inglés y catalán/valenciano.
- Avisos en Reparaciones si SINAC deja de responder o tu red ya no existe.
- Plantilla de automatización para recibir un aviso.

### English

First version.

- Latest official analysis of your water network (fit or unfit), with its date, type
  and sampling point, and the health recommendation if there is one.
- Free chlorine, pH, hardness, nitrate, conductivity, turbidity and *Escherichia
  coli*. Other parameters (sodium, lead, PFAS, trihalomethanes…) disabled by default.
- Setup and change of network from the interface, in Spanish, English and Catalan.
- Notices in Repairs if SINAC stops answering or your network no longer exists.
- Automation blueprint to get a notice.
