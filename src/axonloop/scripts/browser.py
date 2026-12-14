"""Optional Playwright runner: deterministic assertions first, screenshots on failure/opt-in."""
import argparse,json,sys,time,uuid
from pathlib import Path
from urllib.parse import urlparse
from axonloop.core.task_manager import ROOT, P, atomic, now, require
p=argparse.ArgumentParser(description=__doc__);p.add_argument('spec',help='JSON spec, see templates/browser.json');a=p.parse_args();spec=json.loads(Path(a.spec).read_text());url=spec['url'];u=urlparse(url);require(u.scheme in ('http','https') and u.hostname in ('localhost','127.0.0.1','::1'),'Only local test URLs permitted');from playwright.sync_api import sync_playwright
id=uuid.uuid4().hex;out=P/'artifacts'/'browser'/id;out.mkdir(parents=True);result={'at':now(),'id':id,'status':'pass','checks':[],'screenshots':[]};start=time.monotonic()
with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True)
    try:
        for vp in spec.get('viewports',[{'width':1280,'height':800}]):
            page=browser.new_page(viewport=vp);page.set_default_timeout(5000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)[:300]));bad=False
            try:
                response=page.goto(url,wait_until='domcontentloaded');require(response and response.ok,'Navigation failed')
                for c in spec.get('checks',[]):
                    loc=page.locator(c['selector']);kind=c.get('type','visible')
                    if kind=='visible':loc.first.wait_for(state='visible')
                    elif kind=='text':require(c['text'] in loc.first.inner_text(),'Text missing')
                    elif kind=='click':loc.first.click()
                    elif kind=='fill':loc.first.fill(c['value'])
                    elif kind=='url':require(c['text'] in page.url,'URL mismatch')
                    else:raise ValueError('Unknown check: '+kind)
                    result['checks'].append({'viewport':vp,'selector':c['selector'],'type':kind,'status':'pass'})
                require(not errors,'Page errors: '+'; '.join(errors))
            except Exception as e:bad=True;result['status']='fail';result['checks'].append({'viewport':vp,'status':'fail','error':str(e)[:500]})
            if bad or spec.get('capture',False):
                path=out/f"{vp['width']}x{vp['height']}.png";page.screenshot(path=str(path),full_page=False);result['screenshots'].append(str(path.relative_to(ROOT)))
            page.close()
    finally:browser.close()
result['seconds']=round(time.monotonic()-start,2);atomic(out/'result.json',result);print(json.dumps(result,separators=(',',':')));sys.exit(0 if result['status']=='pass' else 1)
