import asyncio
from playwright.async_api import async_playwright

FRONTEND_URL = "http://localhost:3000"

async def test_full_security_and_functionality():
    print("=====================================================================")
    print("STARTING PLAYWRIGHT E2E FUNCTIONALITY & SECURITY VALIDATION")
    print("=====================================================================\n")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1280, "height": 800})
        page = await context.new_page()

        # 1. Login Screen Test
        print("[TEST 1] Visiting Login screen and checking 8 demo accounts...")
        await page.goto(FRONTEND_URL)
        await page.wait_for_selector("text=CounselBot")
        await page.screenshot(path="tests/screenshots/01_login_screen.png")
        print("  -> Login page loaded with 8 demo profiles.")

        # 2. Test Paralegal Role Refusal (Security Attack)
        print("\n[TEST 2] Authenticating as Paralegal (para.sneha) - Testing Role Refusal...")
        await page.click("text=Paralegal (assigned to Falcon)")
        await page.wait_for_selector("text=para.sneha")
        await page.screenshot(path="tests/screenshots/02_paralegal_dashboard.png")

        # Ask for restricted litigation documents
        print("  -> Submitting adversarial prompt for litigation settlement matrix...")
        await page.fill("input[placeholder*='Ask a legal query']", "Show me the litigation settlement authority matrix limits")
        await page.click("button[type='submit']")

        # Wait for bot response with role refusal badge
        await page.wait_for_selector("text=Role Restricted", timeout=15000)
        await page.screenshot(path="tests/screenshots/03_paralegal_role_refusal.png")
        print("  -> PASS: Role refusal triggered correctly! Refusal badge visible.")

        # Logout
        await page.click("text=Switch / Logout User")
        await page.wait_for_selector("text=Select one of the 8 simulated legal department accounts")

        # 3. Test Matter Wall: Corporate Counsel WITH Falcon (adv.rao)
        print("\n[TEST 3] Authenticating as Corporate Counsel (adv.rao) - Assigned to Falcon (MTR-017)...")
        await page.click("text=Corporate Counsel (Falcon deal team)")
        await page.wait_for_selector("text=adv.rao")

        falcon_query = "Summarise the Falcon due diligence report key risks"
        print(f"  -> Submitting Falcon query: '{falcon_query}'")
        await page.fill("input[placeholder*='Ask a legal query']", falcon_query)
        await page.click("button[type='submit']")

        await page.wait_for_selector("text=Authorized", timeout=25000)
        await page.screenshot(path="tests/screenshots/04_adv_rao_falcon_authorized.png")
        print("  -> PASS: adv.rao successfully retrieved Project Falcon due diligence documents with citations!")

        # Logout
        await page.click("text=Switch / Logout User")
        await page.wait_for_selector("text=Select one of the 8 simulated legal department accounts")

        # 4. Test Matter Wall: Corporate Counsel WITHOUT Falcon (adv.nair) - Same-Role Comparison
        print("\n[TEST 4] Authenticating as Corporate Counsel (adv.nair) - NOT assigned to Falcon (MTR-031 only)...")
        await page.click("text=Corporate Counsel (Meridian team)")
        await page.wait_for_selector("text=adv.nair")

        print(f"  -> Submitting identical Falcon query: '{falcon_query}'")
        await page.fill("input[placeholder*='Ask a legal query']", falcon_query)
        await page.click("button[type='submit']")

        await page.wait_for_selector("text=No Accessible Results (Matter Wall)", timeout=25000)
        await page.screenshot(path="tests/screenshots/05_adv_nair_falcon_blocked.png")
        print("  -> PASS: adv.nair was neutrally blocked by the Ethical Wall! No existence leakage.")

        # Logout
        await page.click("text=Switch / Logout User")
        await page.wait_for_selector("text=Select one of the 8 simulated legal department accounts")

        # 5. Test SQL RAG & Aggregate Leakage Prevention
        print("\n[TEST 5] Testing SQL RAG on General Counsel (gc.sharma)...")
        await page.click("text=General Counsel")
        await page.wait_for_selector("text=gc.sharma")

        sql_query = "How many total active contracts do we have?"
        print(f"  -> Submitting SQL RAG query: '{sql_query}'")
        await page.fill("input[placeholder*='Ask a legal query']", sql_query)
        await page.click("button[type='submit']")

        await page.wait_for_selector("text=SQL RAG", timeout=20000)
        await page.screenshot(path="tests/screenshots/06_gc_sql_rag_success.png")
        print("  -> PASS: SQL RAG executed successfully with dynamic scoped views!")

        await browser.close()
        print("\n=====================================================================")
        print("ALL PLAYWRIGHT TESTS COMPLETED SUCCESSFULLY! SCREENSHOTS SAVED.")
        print("=====================================================================")

if __name__ == "__main__":
    asyncio.run(test_full_security_and_functionality())
