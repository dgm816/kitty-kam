# Kitty Kam tasks. Run `just` to list them.

# Settings come from .env (gitignored): UNRAID_HOST, e.g. root@tower
set dotenv-load

# Dev instance on Unraid, separate from the GUI-managed production container.
unraid_host := env("UNRAID_HOST")
unraid_data := env("UNRAID_DATA", "/mnt/user/appdata/kitty-kam-dev")
dev_name := "kitty-kam-dev"
dev_port := "8001"
version := `git rev-parse --short HEAD`

default:
    @just --list

# Install all dependencies
setup:
    cd backend && uv sync
    cd frontend && npm install

# Run the backend in mock mode with auto-reload (port 8000)
dev-backend:
    cd backend && KITTY_MOCK=1 uv run uvicorn app.main:create_app --factory --reload --host 0.0.0.0

# Run the frontend dev server (port 5173, proxies /api); open it on the kiosk with --host
dev-frontend:
    cd frontend && npm run dev -- --host

# Run all tests and checks
check: lint test
    cd frontend && npm test
    cd frontend && npm run check
    cd frontend && npm run build

# Lint and check formatting
lint:
    cd backend && uv run ruff check .
    cd backend && uv run ruff format --check .

# Auto-fix lint issues and format the code
fmt:
    cd backend && uv run ruff check --fix .
    cd backend && uv run ruff format .

# Build the image, run it, and check it serves (needs Docker)
smoke:
    scripts/smoke.sh

# Backend tests
test:
    cd backend && uv run pytest -q

# Build and run the image locally on :8000
docker-up:
    KITTY_VERSION={{version}} docker compose up --build

# Build on the Unraid host over SSH and (re)start the dev instance (kitty-kam-dev, port 8001)
deploy: check
    DOCKER_HOST=ssh://{{unraid_host}} KITTY_VERSION={{version}} KITTY_DATA_HOST={{unraid_data}} \
        KITTY_CONTAINER={{dev_name}} KITTY_PORT={{dev_port}} docker compose -p {{dev_name}} up -d --build
    @echo "deployed {{version}} as {{dev_name}} on port {{dev_port}}"

# Roll back the dev instance to an image already built on the host: just rollback abc1234
rollback tag:
    DOCKER_HOST=ssh://{{unraid_host}} KITTY_VERSION={{tag}} KITTY_DATA_HOST={{unraid_data}} \
        KITTY_CONTAINER={{dev_name}} KITTY_PORT={{dev_port}} docker compose -p {{dev_name}} up -d --no-build

# Start the history over in a container on the Unraid host (asks first, backs up): just reset-history
reset-history container="kitty-kam":
    DOCKER_HOST=ssh://{{unraid_host}} docker exec -it {{container}} python -m app.reset

# Tail the dev instance's logs on the Unraid host
logs:
    DOCKER_HOST=ssh://{{unraid_host}} docker logs -f --tail 100 {{dev_name}}
