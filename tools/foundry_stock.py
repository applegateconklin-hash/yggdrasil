"""Prepare or deliver Rigr's approved Foundry stock through local Administrator."""

import argparse
import json

from tools.local_api import local_request
from yggdrasil.migrations import valid_world_id


STARTER = {
    "wood": 100, "steel": 50, "copper": 30, "brass": 20, "stone": 100, "clay": 50,
    "glass": 30, "fabric": 25, "leather": 20, "fasteners": 250,
    "paints_pigments": 1, "electronic_components": 1,
}


def deliver_stock(origin, world):
    status = local_request(origin, "/api/foundry", mode="admin")
    if status["world"] != world:
        raise RuntimeError("The selected Foundry does not match the specified world.")
    results = []
    for material, quantity in STARTER.items():
        data = {"world": world, "material": material, "quantity": quantity,
                "request_id": "owner-foundry-starter-001-" + material}
        result = local_request(origin, "/api/foundry/give", data, mode="admin")
        results.append({"material": material, "quantity": quantity, **result["receipt"]})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--world", help="The intended 32-character world ID from Administrator or readiness.")
    parser.add_argument("--apply", action="store_true", help="Deliver through the normal local Administrator route.")
    args = parser.parse_args()
    if args.apply and (not valid_world_id(args.world) or not 1 <= args.port <= 65535):
        parser.error("Apply requires the intended world ID and a valid localhost port.")
    result = deliver_stock(f"http://127.0.0.1:{args.port}", args.world) if args.apply else STARTER
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
