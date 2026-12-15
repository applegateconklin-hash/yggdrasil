"""Disposable WATCHTOWER browser fault and HTTPS device qualification."""

from argparse import ArgumentParser
from contextlib import ExitStack, closing
import json
import os
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
from threading import Thread
from time import monotonic

from playwright.sync_api import expect, sync_playwright

from tests.support import MockProvider, until
from tools.browser_qualify import finish_step
from tools.local_api import local_request
from tools.smoke import command
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer, WatchtowerServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.watchtower import DeviceAccess
from yggdrasil.world_manager import WorldManager


def tls_context(directory):
    git_ssl = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "usr" / "bin" / "openssl.exe"
    binary = shutil.which("openssl") or (str(git_ssl) if git_ssl.is_file() else None)
    if not binary:
        raise RuntimeError("OpenSSL is required for the isolated HTTPS test certificate.")
    certificate, private_key = directory / "fixture.crt", directory / "fixture.key"
    args = [binary, "req", "-x509", "-nodes", "-newkey", "rsa:2048", "-days", "1",
            "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
            "-keyout", str(private_key), "-out", str(certificate)]
    subprocess.run(args, check=True, timeout=20, capture_output=True,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, private_key)
    return context


def listen(scope, server):
    worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .05})
    worker.start()
    scope.callback(worker.join, 3)
    scope.callback(server.shutdown)


def verify_foreground_notice(phone, host_page, local, sim):
    phone.get_by_text("Notifications and quiet hours", exact=True).tap()
    phone.get_by_label("Show notices while the mailbox is open").check()
    phone.get_by_label("Quiet hours begin").fill("00:00")
    phone.get_by_label("Quiet hours end").fill("00:00")
    phone.get_by_role("button", name="Save notice settings").tap()
    expect(phone.get_by_text("Notification settings saved.", exact=True)).to_be_visible()
    body = "There is a quiet table by the Archive window."
    sim.provider.outputs.append({"choice": "mail_send", "mail_kind": "note", "body": body})
    finish_step(host_page, local.origin, "mail_send")
    expect(phone.get_by_text("You have an unread letter.", exact=True)).to_be_visible(timeout=16_000)
    expect(phone.get_by_text("1 unread", exact=True)).to_be_visible()
    expect(phone.get_by_text(body, exact=True)).to_be_visible()
    with phone.expect_response(lambda reply: reply.url.endswith("/api/mail/notice") and reply.ok) as replay:
        phone.reload()
    assert replay.value.json()["notice"] is None
    expect(phone.get_by_text("1 unread", exact=True)).to_be_visible()
    phone.get_by_role("button", name="Mark read", exact=True).tap()
    expect(phone.get_by_text("No unread letters", exact=True)).to_be_visible()


def verify(browser, local, remote, sim, output):
    host_page = browser.new_page(viewport={"width": 1400, "height": 1000})
    phone = browser.new_page(is_mobile=True, has_touch=True, viewport={"width": 390, "height": 844},
                             ignore_https_errors=True)
    errors = []
    host_page.on("pageerror", lambda error: errors.append(str(error)))
    phone.on("pageerror", lambda error: errors.append(str(error)))
    phone.goto(remote.origin)
    expect(phone.get_by_role("heading", name="Pair WATCHTOWER")).to_be_visible()
    assert phone.evaluate("fetch('/api/state').then(r=>r.status)") == 401
    host_page.goto(local.origin)
    expect(host_page.locator("#connection")).to_have_text("Local world online")
    host_page.get_by_role("button", name="Administrator", exact=True).click()
    host_page.get_by_role("button", name="Record decision diagnostics", exact=True).click()
    expect(host_page.get_by_role("button", name="Turn off decision diagnostics", exact=True)).to_be_visible()
    finish_step(host_page, local.origin, "awaken")
    expect(host_page.get_by_role("heading", name="WATCHTOWER devices")).to_be_visible()
    for grant in ("Read the Personal Archive", "Enter as a visitor", "Read and send letters", "Give Foundry materials"):
        host_page.get_by_role("checkbox", name=grant).check()
    host_page.get_by_role("button", name="Create pairing code").click()
    code = host_page.locator(".device-controls code")
    expect(code).to_have_count(1)
    phone.get_by_label("Device label").fill("Disposable mobile layout")
    phone.get_by_label("Pairing code").fill(code.inner_text())
    phone.get_by_role("button", name="Request access").tap()
    expect(phone.locator("#pair-status")).to_contain_text("Confirm")
    host_page.get_by_role("button", name="Refresh device requests").click()
    host_page.get_by_role("button", name="Approve device").click()
    expect(phone.locator("#connection")).to_have_text("Private connection online", timeout=12_000)
    expect(phone.get_by_role("button", name="Administrator")).to_be_hidden()
    assert phone.evaluate("fetch('/api/models').then(r=>r.status)") == 403
    phone.wait_for_function("navigator.serviceWorker.ready.then(() => true)")
    manifest = phone.evaluate("fetch('/manifest.webmanifest').then(r=>r.json())")
    assert manifest["display"] == "standalone" and len(manifest["icons"]) == 2

    host_page.get_by_role("button", name="History", exact=True).click()
    with host_page.expect_download() as desktop_log:
        host_page.get_by_role("button", name="Export inhabitant actions (CSV)").click()
    phone.get_by_role("button", name="Events", exact=True).tap()
    with phone.expect_download() as mobile_log:
        phone.get_by_role("button", name="Export inhabitant actions (CSV)").tap()
    for result in (desktop_log.value, mobile_log.value):
        assert result.suggested_filename == "yggdrasil-actions.csv"
    actions = desktop_log.value.path().read_bytes()
    assert actions == mobile_log.value.path().read_bytes() and b",inhabitant,awaken," in actions
    with phone.expect_download() as decision_log:
        phone.get_by_role("button", name="Export decision diagnostics (JSONL)").tap()
    entries = [json.loads(line) for line in decision_log.value.path().read_text().splitlines()]
    assert any(entry.get("outcome") == "committed" for entry in entries)
    host_page.get_by_role("button", name="Controls", exact=True).click()

    phone.get_by_role("button", name="Visitor", exact=True).tap()
    phone.get_by_role("button", name="Enter as Rigr").tap()
    expect(phone.get_by_role("heading", name="South Gate", exact=True)).to_be_visible()
    north = phone.get_by_role("button", name="Walk up")
    north.scroll_into_view_if_needed()
    box = north.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    cdp = phone.context.new_cdp_session(phone)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    try:
        until(lambda: sim.snapshot()["visitor"]["y"] < 704)
    finally:
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    # The chat and layout fixture begins next to the resident rather than
    # spending the browser test traversing the entire map.
    with sim.condition, sim.store.transaction() as db:
        state = sim.store.state(db)
        state["visitor"].update(x=255, y=240)
        sim.store.save(db, state)
    phone.get_by_role("button", name="Expand conversation").tap()
    composer = phone.get_by_role("textbox", name="Message")
    expect(composer).to_be_enabled()
    message = "Hello from the phone layout.\nA second line."
    composer.fill(message)
    phone.set_viewport_size({"width": 844, "height": 390})
    expect(composer).to_have_value(message)
    assert phone.evaluate("document.documentElement.scrollWidth === window.innerWidth")
    phone.get_by_role("button", name="Send", exact=True).tap()
    expect(phone.get_by_text("Delivered", exact=True)).to_be_visible()
    assert sim.conversation()["items"][-1]["body"] == message
    phone.screenshot(path=output / "mobile-conversation-landscape.png")
    phone.set_viewport_size({"width": 390, "height": 844})
    expect(phone.get_by_role("button", name="I have to go")).to_be_visible()
    phone.screenshot(path=output / "mobile-conversation.png")
    phone.get_by_role("button", name="Add farewell note").tap()
    phone.get_by_label("Optional farewell note").fill("Back after the garden walk.")
    phone.get_by_role("button", name="Send note and leave").tap()
    expect(phone.get_by_role("button", name="Observer")).to_have_attribute("aria-current", "page")
    assert not sim.snapshot()["visitor"]["active"]
    leaving = [event for event in sim.snapshot()["events"] if event["kind"] == "leave"]
    assert len(leaving) == 1 and leaving[0]["details"]["note"] == "Back after the garden walk."

    phone.get_by_role("button", name="Mailbox").tap()
    phone.get_by_role("textbox", name="Letter").fill("Please recommend a book.")
    phone.get_by_role("button", name="Send letter").tap()
    expect(phone.get_by_text("Please recommend a book.", exact=True)).to_be_visible()
    assert len(sim.correspondence()["items"]) == 1
    phone.screenshot(path=output / "mobile-mailbox.png")
    verify_foreground_notice(phone, host_page, local, sim)

    host_page.on("dialog", lambda dialog: dialog.accept())
    phone.on("dialog", lambda dialog: dialog.accept())
    host_page.get_by_role("button", name="Foundry", exact=True).click()
    host_page.get_by_label("Material", exact=True).select_option("wood")
    host_page.get_by_label("Quantity", exact=True).fill("100")
    host_page.get_by_role("button", name="Give materials", exact=True).click()
    expect(host_page.get_by_role("status").filter(has_text="Delivery receipt")).to_contain_text("100 pieces of Lumber")

    phone.get_by_role("button", name="Foundry", exact=True).tap()
    stock = phone.get_by_role("list", name="Available stock")
    expect(stock.get_by_role("listitem").filter(has_text="Lumber")).to_contain_text("100 pieces")
    phone.get_by_label("Material", exact=True).select_option("copper")
    phone.get_by_label("Quantity", exact=True).fill("30")
    phone.get_by_label("Delivery note (optional)").fill("Copper for the Foundry.")
    phone.get_by_role("button", name="Give materials", exact=True).tap()
    expect(phone.get_by_role("status").filter(has_text="Delivery receipt")).to_contain_text("30 pieces of Copper")
    expect(stock.get_by_role("listitem").filter(has_text="Copper")).to_contain_text("30 pieces")
    assert phone.evaluate("fetch('/api/world-manager').then(r=>r.status)") == 403
    host_page.get_by_role("button", name="Foundry", exact=True).click()
    expect(host_page.get_by_role("list", name="Available stock").get_by_role("listitem").filter(has_text="Copper")).to_contain_text("30 pieces")
    phone.screenshot(path=output / "mobile-foundry.png", full_page=True)
    host_page.screenshot(path=output / "desktop-foundry.png", full_page=True)
    before = local_request(local.origin, "/api/foundry", mode="admin")
    runtime = sim.runtime_id
    host_page.get_by_role("button", name="World Manager", exact=True).click()
    with (phone.expect_response(lambda reply: reply.url.endswith("/api/foundry") and reply.ok) as paired_stock,
          phone.expect_navigation(wait_until="domcontentloaded"),
          host_page.expect_navigation(wait_until="domcontentloaded")):
        host_page.get_by_role("button", name="Restart simulation", exact=True).click()
    expect(host_page.get_by_role("heading", name="World Manager", exact=True)).to_be_visible()
    assert local.sim is remote.sim and local.sim.runtime_id != runtime
    assert not sim.worker.is_alive()

    expect(phone.locator("#connection")).to_have_text("Private connection online")
    expect(phone.get_by_role("button", name="Foundry", exact=True)).to_have_attribute("aria-current", "page")
    host_page.get_by_role("button", name="Foundry", exact=True).click()
    expect(host_page.get_by_role("list", name="Available stock").get_by_role("listitem").filter(has_text="Copper")).to_contain_text("30 pieces")
    expect(stock.get_by_role("listitem").filter(has_text="Lumber")).to_contain_text("100 pieces")
    after = local_request(local.origin, "/api/foundry", mode="admin")
    assert after == before == paired_stock.value.json()
    assert phone.evaluate("fetch('/api/world-manager').then(r=>r.status)") == 403
    phone.screenshot(path=output / "mobile-foundry-after-restart.png", full_page=True)

    host_page.get_by_role("button", name="Controls", exact=True).click()
    host_page.get_by_role("button", name="Refresh device requests").click()
    host_page.get_by_role("button", name="Revoke device").click()
    expect(phone.get_by_role("heading", name="Pair WATCHTOWER")).to_be_visible(timeout=9_000)
    assert phone.evaluate("fetch('/api/state').then(r=>r.status)") == 401
    assert not errors, errors
    return {"isolated_https": True, "approval_required": True, "private_cookie_session": True, "remote_admin_denied": True,
            "desktop_and_mobile_action_downloads_match": True,
            "owner_mobile_diagnostic_download": True,
            "touch_movement": True, "mobile_multiline_send": True, "landscape_draft_preserved_and_sent": True,
            "noted_farewell": True, "mailbox": True, "foreground_notice_deduplicated_and_read": True,
            "desktop_and_mobile_foundry_delivery": True, "shared_stock": True,
            "world_manager_restart_reopened_same_foundry_and_grant": True,
            "revocation": True, "manifest_and_service_worker": True, "actual_android_device": False,
            "private_network_deployed": False, "page_errors": errors}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    start = monotonic()
    revision = command(["git", "rev-parse", "HEAD"])
    dirty = bool(command(["git", "status", "--porcelain"]))
    context = tls_context(args.output)
    world_path = args.output / "fixture.sqlite3"
    with closing(Store(world_path)) as store, store.transaction() as db:
        state = store.state(db)
        state["config"]["paused"] = True
        store.save(db, state)
    def make_world(store):
        provider = MockProvider([{"choice": "awaken", "title": "Juniper", "body": "A disposable resident for UI checks."}])
        return Simulation(store, provider, LocalArchive(), held=True)

    with ExitStack() as scope:
        manager = scope.enter_context(closing(WorldManager(world_path)))
        sim = manager.start(make_world)
        sim.release_hold()
        local = scope.enter_context(LocalServer(0, sim))
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        origin = f"https://localhost:{port}"
        access = DeviceAccess(args.output / "devices.sqlite3", sim.store.world_id, origin)
        remote = scope.enter_context(WatchtowerServer(port, sim, access, flow=local.flow))
        remote.socket = context.wrap_socket(remote.socket, server_side=True)
        local.watchtower = access
        local.manager = manager
        local.make_world = make_world
        local.prepare_world = lambda world: access

        def attach_world(simulation, device_access):
            local.sim = remote.sim = simulation
            local.watchtower = remote.watchtower = device_access

        local.attach_world = attach_world
        listen(scope, local)
        listen(scope, remote)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", args=["--ignore-certificate-errors"])
            try:
                results = verify(browser, local, remote, sim, args.output)
            finally:
                browser.close()
    results.update(source_commit=revision, working_tree_dirty_at_start=dirty, elapsed_seconds=round(monotonic() - start, 2))
    report = json.dumps(results, indent=2)
    (args.output / "summary.json").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
