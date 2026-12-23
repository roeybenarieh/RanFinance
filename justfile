# Build and start the local development stack.
run:
    docker compose up --build -d
    @echo "Open http://localhost:8080"

# Stop the local development stack.
stop:
    docker compose down
