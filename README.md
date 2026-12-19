# Padrón RUC · Quipu Labs

Cada domingo de madrugada esta tarea descarga el padrón reducido del RUC que SUNAT publica gratis. Se queda con los RUC de los departamentos elegidos (por ahora Junín) y los guarda en la nube de Quipu Labs, en la tabla `padron_ruc`. Así, cuando una caja de QuipuVenta escribe un RUC, el nombre y la dirección salen de nuestra propia base de datos: gratis, sin proveedor y con datos oficiales.

## Secretos (Settings → Secrets and variables → Actions)

- `SUPABASE_URL` (opcional): si no lo creas, se usa `https://pwurkafsiujjkvgunzql.supabase.co`
- `SUPABASE_SERVICE_KEY` = la clave secreta del proyecto. Está en Supabase, en **Project Settings → API Keys**. Usa la *secret key*, o la *service_role* en la pestaña Legacy.

Esa clave da acceso completo a la base de datos. Solo va en los secretos de GitHub: no la pegues en ningún archivo ni chat.

## Correrla a mano

**Actions → Padrón RUC de SUNAT → Run workflow.** Tarda unos minutos.

## Cambiar de región

Crea la variable `DEPARTAMENTOS` (Settings → Secrets and variables → Actions → Variables) con los dos primeros dígitos del ubigeo, separados por coma:

- `12`: Junín (es lo que se usa si no creas la variable)
- `12,09,10`: Junín, Huancavelica y Huánuco
- vacío: todo el Perú. No entra en el plan gratis de Supabase; necesita el plan Pro.

## Cómo saber si funcionó

- En GitHub, en **Actions**, cada ejecución muestra cuántos RUC leyó y cuántos guardó.
- En Supabase, la tabla `padron_cargas` guarda la fecha de cada carga y sus números.

Si SUNAT entrega un archivo incompleto, la tarea no borra nada: deja una nota en `padron_cargas` y GitHub marca la ejecución como fallida.
