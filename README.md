# Monitor de Reputación Digital

Aplicación independiente de **Monitor Biofarma**. Introduce únicamente una URL pública y pulsa **Analizar reputación**. No se requiere un token para esta primera versión.

## Publicar en GitHub y Streamlit

1. En GitHub, crea un repositorio llamado `monitor-reputacion-digital` (privado si es de uso interno).
2. Descomprime el ZIP. Sube los archivos a la raíz del repositorio, incluida la carpeta `.streamlit` si deseas el tema visual. No subas el archivo ZIP como único archivo. La carpeta `tests` es opcional.
3. Confirma los cambios con **Commit directly to the main branch**.
4. Abre https://share.streamlit.io/ y elige crear una app desde GitHub.
5. Selecciona tu nuevo repositorio, rama `main`, **Main file path: `app.py`**.
6. Como App URL escribe solo `monitor-reputacion-digital` o un subdominio disponible, sin `.streamlit.app`.
7. En Advanced settings elige **Python 3.12**. No agregues Secrets: esta versión no tiene credenciales.
8. Pulsa Deploy. No es necesario modificar tu aplicación anterior ni su token. Si deseas limitar el uso al equipo, verifica la visibilidad y permisos de acceso en Streamlit (no basta con que el repositorio sea privado).

## Uso

- Pega, por ejemplo, `https://liferpal.mx/` o el enlace de una sección pública que contenga opiniones.
- Si el sitio entrega reseñas o comentarios en el HTML, el monitor los recupera y clasifica.
- Busca hasta dos secciones del mismo dominio que estén enlazadas explícitamente como opiniones, reseñas o testimonios.
- Obtiene valoraciones agregadas declaradas por las páginas, cuando están disponibles.
- Intenta consultar un feed público de Google News usando el nombre del sitio o su dominio; el servicio es de mejor esfuerzo y puede no estar disponible.
- En Opciones de búsqueda puedes indicar el nombre comercial (si es diferente al dominio), elegir 7, 30 o 90 días para noticias e introducir hasta dos enlaces públicos adicionales de opiniones.
- En la parte superior del resultado aparecerá **Descargar informe Excel**. El archivo se nombra `Reporte_reputacion_AAAA-MM-DD_HH-MM-SS.xlsx`, usando la fecha/hora de Ciudad de México al analizar, y la fecha también se guarda dentro del libro.

## Qué incluye el Excel
8 hojas: Resumen, Opiniones, Valoraciones declaradas, Noticias, Temas comerciales, Oportunidades y alertas, Fuentes y Metodología. No incluye datos de prueba, credenciales ni comentarios inventados.

## Alcance y limitaciones importantes

- El índice favorable es un indicador de la muestra recuperada: 100 × positivas / (positivas + negativas + neutras + mixtas), con al menos 10 registros evaluables y cobertura de clasificación del 20%. Los umbrales son criterios operativos, no garantías estadísticas.
- Los comentarios sin una señal clara quedan sin clasificar. El análisis utiliza reglas en español e inglés y valoraciones numéricas; puede fallar con sarcasmo, negaciones y contexto especializado.
- Las opiniones recuperadas pueden ser testimonios publicados por la propia empresa y no necesariamente independientes. Se presentan sus fuentes y objeto reseñado.
- Las noticias son referencias potenciales, no opiniones. No se califican como positivas/negativas; el RSS público no es una API oficial garantizada ni un buscador exhaustivo. Opcionalmente verifica coincidencias y otras referencias mediante el enlace de búsqueda.
- Seleccionar 90 días solo filtra las noticias disponibles; no recupera retrospectivamente todo Internet. Las opiniones se muestran tal como aparecen en la página, incluidas las que no tienen fecha.
- No se simula un navegador, no se accede a cuentas privadas ni se eluden bloqueos, CAPTCHA o robots.txt. Muchas páginas cargan las reseñas con JavaScript o mediante servicios privados y no podrán analizarse con esta versión.
- Facebook, Instagram, TikTok, Google Maps y marketplaces conocidos muestran acceso limitado: para recuperar sus comentarios se necesitan integraciones autorizadas. No se pide ni usa el token de Monitor Biofarma.
- Los sitios pueden excluir la consulta en robots.txt, bloquearla o no permitirla en sus condiciones. Solo analiza fuentes públicas cuyo uso esté permitido; revisa las condiciones del sitio y no introduzcas URL privadas, personales, con credenciales o enlaces de acceso temporal. No se almacena el nombre de los autores y se omiten correos y teléfonos reconocidos en los textos, pero revisa los reportes antes de compartirlos.
- La app no persiste información en disco. Los resultados se conservan en la sesión actual; descarga cada Excel si necesitas un histórico. No hay actualización automática ni base de datos compartida.
- Consultas con intención comercial son señales, no leads confirmados. Alertas de riesgo requieren revisión humana y no confirman fraude, incidentes ni problemas de salud.

## Archivos

- `app.py`: pantalla de Streamlit, indicadores y botón de descarga.
- `public_web.py`: consulta segura y limitada de sitios públicos, comprobación de robots.txt y restricciones de origen. No permite IP privadas, locales o reservadas.
- `reputation.py`: extracción, deduplicación, clasificación y noticias.
- `report.py`: reporte Excel con fecha.
- `requirements.txt`: dependencias.
- `.streamlit/config.toml`: tema visual y configuración.
- `.gitignore`: excluye entornos locales, archivos de credenciales, caché y reportes.
- `tests/test_app.py`: pruebas unitarias con páginas y RSS simulados.

## Ejecutar localmente (opcional)

```bash
python -m venv .venv
# Activa el entorno virtual según tu sistema.
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Para ejecutar las pruebas: `python -m unittest discover -s tests -v`.

**Validación realizada:** pruebas unitarias con documentos de ejemplo, controles de URL y robots, análisis, clasificación y archivos Excel con y sin registros. La disponibilidad real de sitios y del RSS depende de Streamlit y de las fuentes externas; valida el primer análisis tras desplegar.
