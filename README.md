# deobf-api

Dos deobfuscadores unidos en un solo servicio con API HTTP, oculto tras una ruta secreta.

| Motor | Origen | Cubre |
|---|---|---|
| `caomod` | caomod2077/Deobfuscator-Luraph-V15 (MIT) | Luraph v14.7 · v14.8 · v14.9 · v15 |
| `lc` | larpcorrupt/luraph-v15-v14.x-deobfuscator | Luraph v14.7–14.9 (motores propios), v15, IronBrew 1, traza genérica |

`engine=auto` detecta la versión y prueba en este orden:

- **Luraph v14.x** → caomod → lc v14 → traza
- **Luraph v15** → caomod → lc
- **Otro (IronBrew, desconocido)** → lc

Devuelve el primer resultado que ya no sea la VM de Luraph.

Probado (Linux, Luau 0.739 parcheado):

| Muestra | Resultado | Tiempo |
|---|---|---|
| v14.7 | caomod ✔ (lc ✔) | ~30 s |
| v14.8 | caomod ✔ (lc ✘) | ~54 s |
| v14.9 | caomod ✔ (lc ✘) | ~35 s |
| v15 (JumpForAnimals, 500 KB) | caomod ✔ devirtualizado, 7,200 líneas | ~59 s |
| IronBrew 1 | lc ✔ devirtualizado | ~3 s |

## Desplegar en Railway

1. Sube esta carpeta a un repo **privado** de GitHub.
2. En Railway: **New Project → Deploy from GitHub repo**. Detecta el `Dockerfile` solo; el primer build tarda unos 5 min porque compila Luau.
3. En **Variables** pon:
   - `SECRET_PATH`: una cadena larga y aleatoria, por ejemplo `k7Qm2xV9pLr4Tz8w`. Es la parte "escondida" de la URL.
   - `API_KEYS`: una o varias claves separadas por coma.
   - Opcionales: `WORKERS` (por defecto, los núcleos de CPU), `JOB_TIMEOUT` (600), `MAX_SCRIPT_MB` (8), `MAX_QUEUE` (50), `WAIT_MAX` (100).
4. **Settings → Networking → Generate Domain**.
5. La documentación queda en `https://TU-DOMINIO.up.railway.app/SECRET_PATH/docs`. Cualquier otra ruta responde 404 vacío y `robots.txt` bloquea a los buscadores.

Para generar valores aleatorios: `python3 -c "import secrets;print(secrets.token_urlsafe(16))"`

## CPU

Cada trabajo corre como subproceso (Luau + Python/Node) en la máquina donde está el contenedor, y `WORKERS` trabajos van en paralelo. En Railway usa el CPU de Railway; más vCPU en el plan significa más trabajos a la vez.

Para usar el CPU de **otro servidor** (por ejemplo el VPS donde corre tu bot), corre la misma imagen ahí:

```
docker build -t deobf-api .
docker run -d -p 8080:8080 -e SECRET_PATH=... -e API_KEYS=... deobf-api
```

El bot llama a `http://localhost:8080/SECRET_PATH/api/deobfuscate`.

## Vercel y Lovable

- **Vercel** no sirve para el motor. Sus funciones serverless cortan a los 60–300 s, no dejan correr binarios nativos de larga duración como `luau` y no mantienen procesos vivos.
- **Lovable** solo hospeda el frontend y funciones edge de Supabase; no puede correr Luau/Python.

En los dos casos, la web llama a la API de Railway (ejemplos en `/docs`).

## Local sin Docker

Necesitas Python 3.10+, Node 18+, cmake, ninja y g++. Compila Luau con `python3 docker/patch_luau.py` siguiendo los pasos del `Dockerfile`, copia `luau` y `luau-ast` a `engines/caomod/bin/` y `engines/lc/bin/`, y luego:

```
SECRET_PATH=test API_KEYS=clave python3 server/app.py
```
