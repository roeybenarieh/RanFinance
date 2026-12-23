# Build and start the local development stack.
run:
    docker compose up --build -d
    @set -e; \
        admin_exists="$(docker compose exec -T db psql -U portal -d portal -tAc 'SELECT EXISTS (SELECT 1 FROM admin_accounts)')"; \
        if [ "$admin_exists" = f ]; then \
            printf '%s\n%s\n' '321321321321' '321321321321' | docker compose exec -T api python -m portal.setup_admin --email roey280404@gmail.com; \
        elif [ "$admin_exists" = t ]; then \
            echo "Admin account already exists; existing credentials were preserved."; \
        else \
            echo "Unable to determine whether the admin account exists." >&2; \
            exit 1; \
        fi
    @echo "Open http://localhost:8080"

# Stop the local development stack.
stop:
    docker compose down
