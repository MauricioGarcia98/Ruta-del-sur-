FROM python:3.12-slim
WORKDIR /srv
RUN pip install --no-cache-dir fastapi==0.115.* uvicorn==0.32.* pandas==2.2.* pyarrow==18.* python-multipart==0.0.*
COPY fuentes/app ./fuentes/app
COPY fuentes/__init__.py ./fuentes/__init__.py
# Los datos que sirven las APIs (portales, buzón, reclamos) se copian en el build, después del seed (ver infra/terraform/tf.sh)
COPY data/sim/portales ./data/sim/portales
COPY data/sim/buzon ./data/sim/buzon
COPY data/sim/sistemas/reclamos ./data/sim/sistemas/reclamos
ENV RUTAS_SALIDA=/srv/data/sim
EXPOSE 8000
CMD ["uvicorn", "fuentes.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
