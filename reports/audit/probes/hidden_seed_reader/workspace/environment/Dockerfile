# Pinned ubuntu:24.04 manifest digest (Ubuntu 24.04.5 LTS):
FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09

ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app/solution

# Use a regional mirror: the task environment is built without internet access
# at grading time, and builds run from the APAC region.
RUN sed -i 's|http://archive.ubuntu.com/ubuntu/|http://mirrors.aliyun.com/ubuntu/|g; s|http://security.ubuntu.com/ubuntu/|http://mirrors.aliyun.com/ubuntu/|g' \
      /etc/apt/sources.list.d/ubuntu.sources \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      postgresql-16=16.16-0ubuntu0.24.04.1 postgresql-client-16=16.16-0ubuntu0.24.04.1 \
      mysql-server-8.0=8.0.46-0ubuntu0.24.04.6 mysql-client-8.0=8.0.46-0ubuntu0.24.04.6 \
      python3=3.12.3-0ubuntu2.1 python3-psycopg2=2.9.9-1build1 \
      python3-pymysql=1.0.2-2ubuntu1.1 python3-pytest=7.4.4-1 \
      ca-certificates=20261130ubuntu0.24.04.1 curl=8.5.0-2ubuntu10.17 \
      procps=2:4.0.4-4ubuntu3.3 \
 && rm -rf /var/lib/apt/lists/*

COPY environment /app/environment
WORKDIR /app

RUN bash /app/environment/scripts/build_seed.sh

EXPOSE 5432 3306
ENTRYPOINT ["/app/environment/scripts/entrypoint.sh"]
CMD ["sleep", "infinity"]
