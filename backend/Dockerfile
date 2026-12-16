# Stage 1: Build stage
FROM eclipse-temurin:21-jdk AS builder
WORKDIR /app

ARG MAVEN_CENTRAL_URL=https://maven-central.storage-download.googleapis.com/maven2

COPY --chmod=0755 mvnw .
COPY .mvn .mvn
COPY pom.xml .
COPY src src
RUN --mount=type=cache,target=/root/.m2,sharing=locked \
    MVNW_REPOURL="${MAVEN_CENTRAL_URL%/}" \
    ./mvnw -B --settings .mvn/docker-settings.xml -DskipTests package

# Stage 2: Runtime stage
FROM eclipse-temurin:21-jre
WORKDIR /app

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends --only-upgrade \
      libc-bin libc-gconv-modules-extra libc6 locales \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --system --gid 1001 appgroup \
 && useradd --system --uid 1001 --gid appgroup appuser \
 && mkdir -p /app/uploads/avatars \
 && chown -R appuser:appgroup /app

# Copy the built jar from the builder stage
COPY --from=builder --chown=appuser:appgroup /app/target/*.jar app.jar

# Both services mount this volume and may initialize it first.
RUN install -d -o appuser -g appgroup -m 0700 /run/smile-ai
USER appuser

EXPOSE 8081

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD curl -fsS http://127.0.0.1:8081/actuator/health || exit 1

ENTRYPOINT ["java", "-jar", "app.jar"]
