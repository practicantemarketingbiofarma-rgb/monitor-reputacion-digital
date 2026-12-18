"""Generación del Excel con fecha local mexicana, fuentes y metodología."""
from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo
import re
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from reputation import metrics

def local_date(result):
    return result["now"].astimezone(ZoneInfo("America/Mexico_City"))

def file_name(result):
    return "Reporte_reputacion_"+local_date(result).strftime("%Y-%m-%d_%H-%M-%S")+".xlsx"

def safe_cell(v):
    if isinstance(v,(int,float,bool)) or v is None:return v
    s=re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]","",str(v))[:32750]
    return "'"+s if s.lstrip().startswith(("=","+","-","@")) else s

def build_excel(result):
    wb=Workbook()
    wb.remove(wb.active)
    summary=metrics(result["reviews"])
    def sheet(title,rows,columns=None):
        ws=wb.create_sheet(title)
        cols=columns or list(dict.fromkeys(k for r in rows for k in r))
        if not cols:cols=["Estado"]
        ws.append(cols)
        for row in rows: ws.append([safe_cell(row.get(k)) for k in cols])
        if not rows: ws.append(["Sin registros"]+[None]*(len(cols)-1))
        ws.freeze_panes="A2"
        ws.auto_filter.ref=ws.dimensions
        for cell in ws[1]:
            cell.font=Font(bold=True,color="FFFFFF")
            cell.fill=PatternFill("solid",fgColor="176B79")
            cell.alignment=Alignment(wrap_text=True,vertical="center")
        ws.row_dimensions[1].height=32
        for i,col in enumerate(cols,1):
            long=col in ("Comentario","Fuente","Detalle","Titular","Enlace","Alcance","Temas","Valor")
            ws.column_dimensions[get_column_letter(i)].width=70 if long else max(16,min(36,len(col)+5))
        for row in ws.iter_rows(min_row=2):
            for cell in row:cell.alignment=Alignment(vertical="top",wrap_text=True)
            if any(isinstance(c.value,str) and len(c.value)>85 for c in row):ws.row_dimensions[row[0].row].height=48
        return ws
    info=[
        {"Indicador":"Fecha de análisis (Ciudad de México)","Valor":local_date(result).isoformat(timespec="seconds")},
        {"Indicador":"Fecha de análisis (UTC)","Valor":result["now"].isoformat(timespec="seconds")},
        {"Indicador":"Enlace consultado","Valor":result["url"]},
        {"Indicador":"Nombre buscado en noticias","Valor":result["name"]},
        {"Indicador":"Ventana de noticias (días)","Valor":result["days"]},
        {"Indicador":"Opiniones recuperadas","Valor":summary["total"]},
        {"Indicador":"Evaluables","Valor":summary["evaluable"]},
        {"Indicador":"Cobertura de clasificación (%)","Valor":summary["coverage"] if summary["coverage"] is not None else "N/D"},
        {"Indicador":"Índice favorable de la muestra / 100","Valor":summary["score"] if summary["score"] is not None else "N/D"},
    ]
    for label in ("Positivo","Negativo","Neutral","Mixto","Consulta","Sin clasificar"):
        info.append({"Indicador":label,"Valor":summary["count"][label]})
    info.extend([{"Indicador":"Consultas con intención comercial","Valor":summary["queries"]},
                 {"Indicador":"Señales a revisar","Valor":summary["risk"]},
                 {"Indicador":"Referencias en noticias","Valor":len(result["news"]) if result["news_status"].startswith("RSS de noticias") else "N/D"},
                 {"Indicador":"Estado de noticias","Valor":result["news_status"]}])
    sheet("Resumen",info)
    sheet("Opiniones",result["reviews"],["Fuente","Origen","Dominio","Objeto reseñado","Tipo","Fecha publicada","Comentario","Valoración","Mínimo","Máximo","Sentimiento","Señales","Consulta comercial","Revisar alerta","Temas"])
    sheet("Valoraciones declaradas",result["ratings"],["Fuente","Dominio","Objeto reseñado","Valoración","Mínimo","Máximo","Núm. reseñas declarado","Núm. valoraciones declarado"])
    sheet("Noticias",result["news"],["Titular","Medio","Fecha UTC","Enlace","Tipo"])
    sheet("Temas comerciales",[{"Tema":k,"Opiniones con coincidencia":v} for k,v in summary["topics"].most_common()],["Tema","Opiniones con coincidencia"])
    sheet("Oportunidades y alertas",[r for r in result["reviews"] if r["Consulta comercial"] or r["Revisar alerta"]],["Fuente","Objeto reseñado","Fecha publicada","Comentario","Sentimiento","Consulta comercial","Revisar alerta","Temas"])
    sheet("Fuentes",result["sources"],["Fuente","Estado","Detalle"])
    sheet("Metodología",[
        {"Concepto":"Alcance","Alcance":"Solo enlaces consultados y opiniones explícitas accesibles en HTML público. No abarca todas las opiniones de Internet; puede incluir testimonios seleccionados por el sitio."},
        {"Concepto":"Índice","Alcance":"100 × positivos / (positivos + negativos + neutros + mixtos). Mínimo de 10 evaluables y cobertura de 20%. Consultas y sin clasificar no entran. Umbrales operativos no estadísticos."},
        {"Concepto":"Clasificación","Alcance":"Reglas léxicas en español e inglés y valoraciones numéricas. No es un modelo semántico completo. Puede fallar con sarcasmo, negaciones complejas o lenguaje especializado."},
        {"Concepto":"Fecha","Alcance":"El informe registra hora de análisis. Las opiniones se incluyen tal como aparecen, incluso sin fecha; el periodo elegido aplica solo a noticias."},
        {"Concepto":"Fuentes externas","Alcance":"El RSS público de Google News funciona de mejor esfuerzo y no tiene garantía de cobertura. Sus titulares no se califican como opiniones. Verifica coincidencias de marca."},
        {"Concepto":"Valoraciones declaradas","Alcance":"La valoración agregada publicada por el sitio se muestra separada; no equivale a comentarios individuales recuperados ni constituye verificación independiente."},
        {"Concepto":"Seguridad y permisos","Alcance":"No se utilizan cookies ni tokens, ni se eluden bloqueos o robots.txt. Las plataformas sociales y marketplaces requieren integraciones autorizadas."},
        {"Concepto":"Riesgos","Alcance":"Los términos de alerta requieren revisión humana; no confirman una incidencia, fraude ni un problema sanitario."},
    ])
    output=BytesIO()
    wb.save(output)
    return output.getvalue()
