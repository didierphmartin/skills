# Builds and tests the converted project from a clean checkout (how it is started is the --start setting's
# business: the Spring Boot jar is not repackaged here, so a project without a start point builds too).
FROM maven:3.9.9-eclipse-temurin-21
WORKDIR /app
COPY pom.xml .
COPY src ./src
RUN mvn -B -q verify -Dspring-boot.repackage.skip=true
CMD ["mvn", "-B", "-q", "-o", "test"]
