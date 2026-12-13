"""Native Chrome through localhost. Run 'before' and 'after' around a full service restart."""
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect

base="http://127.0.0.1:48210"
out=Path(os.environ.get("D01_SCREENSHOTS","acceptance/screenshots"))
out.mkdir(exist_ok=True)
receipt=Path(os.environ["D01_RUNTIME"])/"browser-restart.json"
assert receipt.parent.name.startswith("acceptance")
external=[]
errors=[]
def observe(ctx):
    def guard(route):
        if urlsplit(route.request.url).hostname not in ("127.0.0.1","localhost",None):
            external.append(route.request.url)
            route.abort()
        else:route.continue_()
    ctx.route("http**://**/*",guard)
    ctx.on("page",lambda p:p.on("pageerror",lambda e:errors.append(str(e))))
def fits(p,w):
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth"),w
def capture(p,name):
    p.screenshot(path=str(out/(name+".png")),full_page=True,animations="disabled")
def ready_photo(p):
    expect(p.locator(".canvas img")).to_be_visible()
def direction(p):
    element=p.get_by_text("Design direction",exact=True)
    if not p.get_by_label("Your design note").is_visible():element.click()
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="chrome")
    ctx=browser.new_context(viewport={"width":1440,"height":940})
    observe(ctx);p=ctx.new_page();p.set_default_timeout(12000)
    if sys.argv[1]=="before":
        p.goto(base);expect(p.get_by_role("heading",level=1)).to_contain_text("Redesign")
        p.keyboard.press("Tab");expect(p.get_by_text("Skip to content")).to_be_focused()
        p.get_by_role("slider").focus();p.keyboard.press("End");expect(p.get_by_role("slider")).to_have_value("100")
        p.get_by_role("slider").press("Home");expect(p.get_by_role("slider")).to_have_value("0")
        p.locator("h1").click();p.evaluate("scrollTo(0,0)")
        capture(p,"01-landing-1440")
        p.get_by_role("link",name="Design with AI →").click()
        expect(p.get_by_role("heading",name="Choose a room photo")).to_be_visible()
        capture(p,"02-new-project")
        p.get_by_label("Authorized sample file").set_input_files({"name":"private.jpg","mimeType":"image/jpeg","buffer":b"unrecognized"})
        expect(p.locator("section[role=alert]")).to_contain_text("does not match")
        p.get_by_role("button",name="Sunlit living room").click()
        p.wait_for_url("**view=workspace**")
        p.get_by_role("combobox",name="Property",exact=True).select_option("home")
        p.get_by_text("Living room",exact=True).click()
        p.get_by_text("Dining room",exact=True).click()
        capture(p,"03-context")
        p.get_by_role("button",name="Confirm context").click()
        expect(p.get_by_role("button",name="Edit context")).to_be_visible()
        ready_photo(p)
        direction(p);p.get_by_label("Your design note").fill("Keep both cushions and explore warm olive.")
        p.get_by_label("Appearance preferences").select_option("defer")
        p.get_by_role("button",name="Save draft",exact=True).click()
        expect(p.get_by_role("status")).to_have_text("Saved locally")
        p.get_by_role("button",name="Simulated idea",exact=True).click()
        expect(p.locator(".canvas figcaption")).to_contain_text("Simulated idea")
        p.get_by_role("button",name="Save idea",exact=True).click()
        expect(p.get_by_role("button",name="Remove saved idea")).to_be_visible()
        ready_photo(p);capture(p,"04-workspace-1440")
        second=ctx.new_page();second.goto(p.url);ready_photo(second);direction(second)
        second.get_by_label("Your design note").fill("Older tab edit")
        direction(p);p.get_by_label("Your design note").fill("Keep the original chair.")
        p.get_by_role("button",name="Save draft",exact=True).click()
        expect(p.get_by_role("status")).to_have_text("Saved locally")
        second.get_by_role("button",name="Save draft",exact=True).click()
        expect(second.locator("section[role=alert]")).to_contain_text("project changed")
        capture(second,"05-stale-conflict")
        second.get_by_role("button",name="Reopen saved revision").click();direction(second)
        expect(second.get_by_label("Your design note")).to_have_value("Keep the original chair.")
        # Simulate a lost ACK only after the real backend committed the draft.
        api="**/studio-api/v1/projects/*/drafts";lost=[]
        def lose_ack(route):
            upstream=route.fetch();assert upstream.ok
            lost.append(upstream.json()["project"]["rev"])
            route.abort()
        second.route(api,lose_ack,times=1)
        second.get_by_label("Your design note").fill("A saved plan after reconnecting.")
        second.get_by_role("button",name="Save draft",exact=True).click()
        expect(second.get_by_role("button",name="Retry same request")).to_be_visible()
        second.get_by_role("button",name="Retry same request").click()
        expect(second.get_by_role("status")).to_have_text("Saved locally")
        expect(second.get_by_text("Saved revision "+str(lost[0]),exact=False).first).to_be_visible()
        p.goto(second.url);ready_photo(p);project_url=p.url
        for width in (320,360,390,768,1440):
            mobile=browser.new_context(viewport={"width":width,"height":850},has_touch=width<500)
            observe(mobile);tab=mobile.new_page();tab.goto(project_url);ready_photo(tab)
            fits(tab,width)
            if width<500:tab.get_by_role("button",name="Simulated idea",exact=True).tap()
            else:tab.get_by_role("button",name="Simulated idea",exact=True).focus();tab.keyboard.press("Enter")
            expect(tab.locator(".canvas figcaption")).to_contain_text("Simulated idea")
            capture(tab,"workspace-"+str(width));mobile.close()
            print("PASS responsive and input",width,flush=True)
        p.goto(base+"/?view=projects&actor=studio-b")
        expect(p.get_by_role("heading",name="Projects",exact=True)).to_be_visible()
        p.goto(project_url.replace("studio-a","studio-b"));expect(p.locator("section[role=alert]")).to_contain_text("unavailable")
        receipt.write_text(json.dumps({"url":project_url,"rev":lost[0]}))
        print("PASS real UI06 sample upload, context, shortlist, stale two tabs, lost ACK retry, cross-owner denial")
    else:
        data=json.loads(receipt.read_text());p.goto(data["url"]);ready_photo(p)
        expect(p.get_by_role("button",name="Remove saved idea")).to_be_visible()
        direction(p);expect(p.get_by_label("Your design note")).to_have_value("A saved plan after reconnecting.")
        p.get_by_text("Revision history",exact=True).click()
        expect(p.locator(".row").first).to_contain_text("Revision "+str(data["rev"]))
        p.get_by_role("link",name="My projects",exact=True).click()
        expect(p.get_by_role("link",name="Sunlit living room",exact=False).first).to_be_visible()
        capture(p,"06-projects-after-restart")
        print("PASS brand-new browser after API, PostgreSQL and Next restart; exact draft revision, shortlist, history and list")
    browser.close()
assert external==[] and errors==[],(external,errors)
print("PASS no external requests or uncaught page errors in browser; Chrome",browser.version)
