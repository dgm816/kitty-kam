# Kitty Kam tasks. Run `just` to list them.

# Docker host for `just deploy` (an SSH target). Override: UNRAID_HOST=root@tower just deploy
unraid_host := env("UNRAID_HOST", "root@<unraid-host>")
unraid_data := env("UNRAID_DATA", "/mnt/user/appdata/kitty-kam")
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

# Build on the Unraid host over SSH and (re)start the container
deploy: check
    # Create the appdata dir owned by the container user (99:100, nobody:users).
    ssh {{unraid_host}} 'mkdir -p {{unraid_data}} && chown 99:100 {{unraid_data}}'
    DOCKER_HOST=ssh://{{unraid_host}} KITTY_VERSION={{version}} KITTY_DATA_HOST={{unraid_data}} \
        docker compose up -d --build
    @echo "deployed {{version}} to {{unraid_host}}"

# Roll back to an image already built on the host: just rollback abc1234
rollback tag:
    DOCKER_HOST=ssh://{{unraid_host}} KITTY_VERSION={{tag}} KITTY_DATA_HOST={{unraid_data}} \
        docker compose up -d --no-build

# Tail container logs on the Unraid host
logs:
    DOCKER_HOST=ssh://{{unraid_host}} docker logs -f --tail 100 kitty-kam
