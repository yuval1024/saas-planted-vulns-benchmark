# app-02 (benchmark alias), boot-verify image. The official image at the SAME version supplies the
# runtime (venv, built frontend bundle, collected static, uwsgi). We overlay the stripped and planted
# server-side source (build context app/ = apps/app-02/) so the planted Python/template code runs as shipped.
FROM sissbruecker/linkding:1.47.0
USER root
COPY app/ /etc/linkding/
# The stripper renamed the absolute path /etc/linkding -> /etc/app102 in bootstrap.sh (LESSONS L5): map it.
RUN ln -s /etc/linkding /etc/app102 && mkdir -p /etc/linkding/data && chmod +x /etc/linkding/bootstrap.sh
COPY seed.py /opt/bench/seed.py
# Testbed personas + no outbound traffic (dead proxy, background tasks off), same as apps/<name>/compose.yml.
ENV LD_SUPERUSER_NAME=admin LD_SUPERUSER_PASSWORD=Admin-pass-1 LD_DISABLE_BACKGROUND_TASKS=True \
    LD_DISABLE_URL_VALIDATION=True HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9 \
    NO_PROXY=localhost,127.0.0.1
EXPOSE 9090
WORKDIR /etc/linkding
CMD ["./bootstrap.sh"]
