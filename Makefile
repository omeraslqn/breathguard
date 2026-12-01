.PHONY: build dashboard-install dashboard-replay

BUILD_DIR ?= build

build:
	cmake -S . -B $(BUILD_DIR)
	cmake --build $(BUILD_DIR)

dashboard-install:
	cd dashboard/web && npm install

dashboard-replay: build
	@if [ ! -d dashboard/web/node_modules ]; then $(MAKE) dashboard-install; fi
	uv run --with numpy python dashboard/gen_replay_csvs.py --sim-cli $(BUILD_DIR)/bg_sim_cli --out-dir $(BUILD_DIR)/replay
	@bash -c ' \
	  set -euo pipefail; \
	  uv run --with-requirements dashboard/requirements.txt python dashboard/bridge.py \
	    --replay-qnx $(BUILD_DIR)/replay/qnx.csv \
	    --replay-linux $(BUILD_DIR)/replay/linux.csv & \
	  BRIDGE_PID=$$!; \
	  trap "kill $$BRIDGE_PID 2>/dev/null || true" EXIT INT TERM; \
	  npm --prefix dashboard/web run dev -- --host 127.0.0.1 --port 5173 \
	'
