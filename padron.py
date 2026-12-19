"""Padrón RUC de SUNAT → nube Quipu Labs.

Descarga el padrón reducido del RUC (gratis, lo publica SUNAT todos los días), se queda con los
departamentos elegidos y lo guarda en la tabla padron_ruc de Supabase. Al final borra los RUC que
ya no vinieron. Solo usa la biblioteca estándar de Python.

Variables de entorno:
  SUPABASE_URL          https://<ref>.supabase.co
  SUPABASE_SERVICE_KEY  clave secreta (service_role) del proyecto
  DEPARTAMENTOS         primeros 2 dígitos del ubigeo, separados por coma. 12 = Junín.
                        Vacío = todo el Perú (necesita Supabase Pro).
"""
import io, json, os, re, sys, time, unicodedata, urllib.request, urllib.error, zipfile, datetime

PAGINA = "https://www.sunat.gob.pe/descargaPRR/mrc137_padron_reducido.html"
RESPALDO = "http://www2.sunat.gob.pe/padron_reducido_ruc.zip"
LOTE = 1000
UA = {"User-Agent": "Mozilla/5.0 (QuipuLabs padron-ruc)"}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def pedir(url, data=None, headers=None, metodo=None, intentos=5, espera=60):
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})}, method=metodo)
            return urllib.request.urlopen(req, timeout=espera)
        except urllib.error.HTTPError as e:
            cuerpo = e.read()[:300].decode("utf-8", "replace")
            if e.code < 500 and e.code != 429:
                raise RuntimeError(f"{e.code} en {url.split('?')[0]}: {cuerpo}")
            log(f"  intento {i+1}: error {e.code}, reintento")
        except Exception as e:  # red caída, tiempo agotado
            log(f"  intento {i+1}: {e}, reintento")
        time.sleep(min(60, 5 * 2 ** i))
    raise RuntimeError(f"No se pudo abrir {url.split('?')[0]}")


def enlace_zip():
    """Busca el enlace del .zip en la página oficial; si no lo halla, usa el conocido."""
    try:
        html = pedir(PAGINA, espera=60).read().decode("latin-1", "replace")
        for href in re.findall(r'href=["\']([^"\']+\.zip)["\']', html, re.I):
            if "padron_reducido_ruc" in href.lower() and "anexo" not in href.lower():
                return urllib.request.urljoin(PAGINA, href)
    except Exception as e:
        log("No se pudo leer la página de SUNAT:", e)
    return RESPALDO


def descargar(url, destino):
    log("Descargando", url)
    r = pedir(url, espera=300)
    total = 0
    with open(destino, "wb") as f:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
            total += len(b)
            if total % (50 << 20) < (1 << 20):
                log(f"  {total >> 20} MB")
    log(f"Descargado: {total >> 20} MB")
    if total < 1 << 20:
        raise RuntimeError("El archivo descargado es demasiado pequeño; SUNAT no lo entregó bien.")


def clave(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z]", "", t)


def limpio(v):
    v = (v or "").strip()
    return "" if v in ("-", "----", "--") else v


def direccion(c):
    """Arma la dirección fiscal con las columnas sueltas del padrón."""
    partes = []
    via = " ".join(x for x in (limpio(c.get("TIPODEVIA")), limpio(c.get("NOMBREDEVIA"))) if x)
    if via:
        partes.append(via)
    for k, et in (("NUMERO", "NRO. "), ("KILOMETRO", "KM. "), ("MANZANA", "MZA. "), ("LOTE", "LOTE "),
                  ("DEPARTAMENTO", "DPTO. "), ("INTERIOR", "INT. ")):
        v = limpio(c.get(k))
        if v:
            partes.append(et + v)
    zona = " ".join(x for x in (limpio(c.get("CODIGODEZONA")), limpio(c.get("TIPODEZONA"))) if x)
    if zona:
        partes.append(zona)
    return " ".join(partes)[:300]


class Nube:
    def __init__(self, url, key):
        self.url = url.rstrip("/") + "/rest/v1"
        self.h = {"apikey": key, "Content-Type": "application/json"}
        if key.startswith("eyJ"):
            self.h["Authorization"] = "Bearer " + key

    def post(self, ruta, cuerpo, prefer="return=minimal"):
        return pedir(self.url + ruta, json.dumps(cuerpo).encode(), {**self.h, "Prefer": prefer}, "POST", espera=120)

    def contar(self):
        r = pedir(self.url + "/padron_ruc?select=ruc&limit=1", headers={**self.h, "Prefer": "count=exact"})
        fin = r.headers.get("Content-Range", "*/0").split("/")[-1]
        return int(fin) if fin.isdigit() else 0


def main():
    url, key = os.environ.get("SUPABASE_URL", ""), os.environ.get("SUPABASE_SERVICE_KEY", "")
    if not url or not key:
        sys.exit("Faltan SUPABASE_URL y SUPABASE_SERVICE_KEY (en GitHub: Settings → Secrets → Actions).")
    deps = tuple(d.strip() for d in os.environ.get("DEPARTAMENTOS", "12").split(",") if d.strip())
    archivo = os.environ.get("PADRON_ZIP") or "padron.zip"
    nube, hoy = Nube(url, key), datetime.date.today().isoformat()

    antes = nube.contar()
    carga = json.loads(nube.post("/padron_cargas", {"filtro": ",".join(deps) or "TODO"}, "return=representation").read())[0]["id"]
    log(f"Carga {carga}: departamentos {deps or 'todos'}; hoy hay {antes} RUC en la nube")

    if not os.environ.get("PADRON_ZIP"):
        descargar(enlace_zip(), archivo)

    with zipfile.ZipFile(archivo) as z:
        nombre = max((i for i in z.infolist() if i.filename.lower().endswith(".txt")), key=lambda i: i.file_size).filename
        log("Leyendo", nombre)
        with io.TextIOWrapper(z.open(nombre), encoding="latin-1", errors="replace", newline="") as f:
            cab = [clave(x) for x in f.readline().rstrip("\r\n").split("|")]
            idx = {k: i for i, k in enumerate(cab) if k}
            req = ["RUC", "NOMBREORAZONSOCIAL", "ESTADODELCONTRIBUYENTE", "CONDICIONDEDOMICILIO", "UBIGEO"]
            falta = [k for k in req if k not in idx]
            if falta:
                raise RuntimeError(f"El padrón cambió de formato; faltan columnas {falta}. Cabecera: {cab}")
            leidos = guardados = 0
            lote, vistos = [], set()
            for linea in f:
                leidos += 1
                p = linea.rstrip("\r\n").split("|")
                if len(p) < len(req):
                    continue
                c = {k: (p[i] if i < len(p) else "") for k, i in idx.items()}
                ruc, ubi = c["RUC"].strip(), c["UBIGEO"].strip()
                if not re.fullmatch(r"\d{11}", ruc) or (deps and not ubi.startswith(deps)) or ruc in vistos:
                    continue
                vistos.add(ruc)
                lote.append({"ruc": ruc, "razon_social": c["NOMBREORAZONSOCIAL"].strip()[:300],
                             "estado": c["ESTADODELCONTRIBUYENTE"].strip(), "condicion": c["CONDICIONDEDOMICILIO"].strip(),
                             "ubigeo": ubi, "direccion": direccion(c), "actualizado": hoy})
                if len(lote) >= LOTE:
                    nube.post("/padron_ruc?on_conflict=ruc", lote, "resolution=merge-duplicates,return=minimal")
                    guardados += len(lote)
                    lote = []
                    if guardados % 50000 == 0:
                        log(f"  {guardados} guardados de {leidos} leídos")
            if lote:
                nube.post("/padron_ruc?on_conflict=ruc", lote, "resolution=merge-duplicates,return=minimal")
                guardados += len(lote)

    log(f"Leídos {leidos}, guardados {guardados}")
    # Si el archivo vino incompleto, no se borra nada (se evita vaciar el padrón por un error de SUNAT).
    if antes and guardados < antes * 0.8:
        nota = f"Solo llegaron {guardados} de {antes} RUC: no se borró nada por seguridad."
        log(nota)
        pedir(nube.url + f"/padron_cargas?id=eq.{carga}", json.dumps({"fin": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "leidos": leidos, "guardados": guardados, "nota": nota}).encode(), {**nube.h, "Prefer": "return=minimal"}, "PATCH")
        sys.exit(1)
    borrados = json.loads(nube.post("/rpc/qv_padron_cerrar", {"p_carga": carga, "p_fecha": hoy, "p_leidos": leidos,
                                    "p_guardados": guardados}, "return=representation").read())
    log(f"Listo. Borrados {borrados} RUC que ya no estaban en el padrón.")


if __name__ == "__main__":
    main()
