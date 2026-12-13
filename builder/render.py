"""Spec + computed data -> report HTML (BCCo dark/gold house style, same as the Dhai Chaal report)."""
import html, json

SITE = "https://reports.boringcopycompany.com"
A = "/assets/v1"  # shared assets: chart.js, report.css, BCCo logos


def fm(n):
    n = float(n or 0)
    if n >= 1e6: return (f"{n/1e6:.2f}".rstrip("0").rstrip(".") if n < 1e8 else f"{n/1e6:.0f}") + "M"
    if n >= 1e3: return f"{n/1e3:.0f}K"
    return str(int(n))


def e(s): return html.escape(str(s or ""), quote=True)


def render(spec, d, page_url, draft=False):
    c = spec["copy"]; o = spec.get("options", {}); t = d["tot"]
    title = c.get("title") or f"{spec['campaign']} — {spec.get('campaign_type','Campaign')} Report"
    og_img = page_url.rstrip("/") + "/og.jpg?v=" + str(spec.get("version", 1))
    client = (f'<img class="brandlogo client" src="logo.png" alt="{e(spec["brand"])}">' if spec.get("has_logo")
              else f'<span class="brandlogo clientword">{e(spec.get("client_word") or spec["brand"])}</span>')
    tracker = ""
    if spec.get("tracker_url") and o.get("show_tracker", True):
        tracker = (f'<div class="trkrow reveal"><span class="trklead">Live post tracker &#8212;</span>'
                   f'<a class="trk" href="{e(spec["tracker_url"])}" target="_blank" rel="noopener"><span class="ll-icon">&#128279;</span> '
                   f'Full campaign tracker <span class="ll-arrow">&#8599;</span></a></div>')
    split = ""
    if t.get("foc") and o.get("show_paid_foc_split", True):
        split = (f'<div class="split"><div><b>{t["paid"]}</b><span>Paid posts</span></div>'
                 f'<div><b>{t["foc"]}</b><span>FOC deliverables</span></div></div>')
    else:
        split = '<div class="note">Live creator deliverables</div>'
    n_tiers = len(d["tiers"])
    bg = '<div class="herobg" style="background-image:url(\'bg.jpg\')"></div>' if spec.get("has_bg") else ""
    secn = iter(["01", "02", "03", "04", "05", "06"])
    sec = lambda: next(secn)
    data_js = {"totals": t, "cats": d["tiers"], "topViews": d["top"]}
    thumbs_js = {k: {"src": "thumbs/" + k + ".jpg", "uri": v} for k, v in d["thumbs"].items()}
    show_mix = o.get("show_mix", True); show_gal = o.get("show_gallery", True) and bool(d["thumbs"])

    out = f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{e(title)}</title>
{'<meta name="robots" content="noindex,nofollow">' if draft else ''}
<meta property="og:type" content="website">
<meta property="og:site_name" content="Boring Copy Company">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(c.get('og_desc'))}">
<meta property="og:image" content="{e(og_img)}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:url" content="{e(page_url)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{e(title)}">
<meta name="twitter:description" content="{e(c.get('og_desc'))}">
<meta name="twitter:image" content="{e(og_img)}">
<link rel="icon" href="{A}/favicon.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,300;9..144,400;9..144,500;9..144,600&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<script src="{A}/chart.js"></script>
<link rel="stylesheet" href="{A}/report.css">
<style>{spec.get("custom_css","")}</style>
</head>
<body>
<div class="aura"></div>
<header class="hero">
  {bg}
  <div class="herofade"></div>
  <div class="wrap">
    <div class="lockup reveal">
      {client}
      <span class="lx">&times;</span>
      <img class="brandlogo bcco" src="{A}/bcco_hero.png" alt="Boring Copy Company">
      <span class="lkr">{e(c.get('kicker') or 'Campaign Report')}</span>
    </div>
    <h1 class="reveal serif">{e(c.get('h1') or spec['campaign'])}<br><em>{e(c.get('h1_em') or spec.get('campaign_type',''))}</em></h1>
    <p class="sub reveal">{c.get('sub','')}</p>
    <div class="meta reveal">
      <span><b>{fm(t['views'])}</b> Views</span>
      <span><b>{fm(t['eng'])}</b> Engagements</span>
      {f"<span><b>{fm(t['reach'])}</b> Reach</span>" if t['reach'] else ''}
      <span><b>{t['posts']}</b> Posts</span>
    </div>
    {tracker}
    <div class="scrollcue reveal"><span class="dot"></span> Scroll to explore</div>
  </div>
</header>

<section id="summary">
  <div class="wrap">
    <div class="shead reveal"><span class="snum">{sec()}</span><h2 class="serif">The headline numbers</h2></div>
    <div class="kpis">
      <div class="kpi reveal"><div class="num" data-count="{t['views']}" data-fmt="m">0</div><div class="lab">Total Views</div><div class="note">Across {t['posts']} posts, {n_tiers} tier{'s' if n_tiers!=1 else ''}</div></div>
      {f'<div class="kpi reveal"><div class="num" data-count="{t["reach"]}" data-fmt="m">0</div><div class="lab">Total Reach</div><div class="note">Unique accounts reached</div></div>' if t['reach'] else ''}
      <div class="kpi reveal"><div class="num" data-count="{t['eng']}" data-fmt="m">0</div><div class="lab">Total Engagement</div><div class="note">Likes + comments + shares + saves</div></div>
      <div class="kpi reveal"><div class="num" data-count="{t['likes']}" data-fmt="m">0</div><div class="lab">Likes</div><div class="note">Primary reactions</div></div>
      <div class="kpi reveal"><div class="num" data-count="{t['shares']}" data-fmt="k">0</div><div class="lab">Shares</div><div class="note">Earned distribution</div></div>
      <div class="kpi reveal"><div class="num" data-count="{t['saves']}" data-fmt="k">0</div><div class="lab">Saves</div><div class="note">Intent signal</div></div>
      <div class="kpi reveal"><div class="num" data-count="{t['posts']}" data-fmt="n">0</div><div class="lab">Total Posts</div>{split}</div>
      <div class="kpi reveal"><div class="num" data-count="{t['comments']}" data-fmt="k">0</div><div class="lab">Comments</div><div class="note">Conversation</div></div>
    </div>
    <div class="cpv reveal">
      <div class="big"><span data-count="{t['views']}" data-fmt="m">0</span></div>
      <div class="side">
        <div class="tag">Total views</div>
        <h3>{e(c.get('cpv_h3'))}</h3>
        <p>{c.get('cpv_p','')}</p>
      </div>
    </div>
  </div>
</section>

<section id="category">
  <div class="wrap">
    <div class="shead reveal"><span class="snum">{sec()}</span><h2 class="serif">Performance by creator tier</h2></div>
    <p class="sdesc reveal">{c.get('tier_desc','')}</p>
    <div class="chartwrap reveal">
      <div class="chartcard">
        <div class="charthd">Views by tier</div>
        <div class="chartbox" style="height:{max(220, 68 * n_tiers)}px"><canvas id="cViews"></canvas></div>
      </div>
    </div>
    <div class="tablewrap reveal">
      <table id="tCat" class="tbl">
        <thead><tr><th>Creator tier</th><th class="r">Posts</th><th class="r">Views</th><th class="r">Engagement</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>
  </div>
</section>
'''
    if show_mix:
        out += f'''
<section id="mix">
  <div class="wrap">
    <div class="shead reveal"><span class="snum">{sec()}</span><h2 class="serif">Engagement mix</h2></div>
    <p class="sdesc reveal">{c.get('mix_desc','')}</p>
    <div class="mixwrap reveal">
      <div class="chartcard"><div class="charthd">Engagement breakdown</div><div class="chartbox" style="height:300px"><canvas id="cMix"></canvas></div></div>
      <div class="mixnotes">
        <div class="mixrow"><span class="mkdot" style="background:#E7A935"></span><div><b>{t['likes']:,}</b> Likes<span>{(t['likes']/t['eng']*100 if t['eng'] else 0):.0f}% of engagement</span></div></div>
        <div class="mixrow"><span class="mkdot" style="background:#8C90A0"></span><div><b>{t['shares']:,}</b> Shares<span>Earned reach &mdash; {(t['shares']/t['eng']*100 if t['eng'] else 0):.0f}%</span></div></div>
        <div class="mixrow"><span class="mkdot" style="background:#C8921F"></span><div><b>{t['saves']:,}</b> Saves<span>Intent signal &mdash; {(t['saves']/t['eng']*100 if t['eng'] else 0):.0f}%</span></div></div>
        <div class="mixrow"><span class="mkdot" style="background:#54545E"></span><div><b>{t['comments']:,}</b> Comments<span>Direct conversation</span></div></div>
      </div>
    </div>
  </div>
</section>
'''
    out += f'''
<section id="top">
  <div class="wrap">
    <div class="shead reveal"><span class="snum">{sec()}</span><h2 class="serif">Top performers</h2></div>
    <p class="sdesc reveal">{c.get('top_desc','')}</p>
    <div class="tablewrap reveal">
      <table id="tViews" class="tbl ptable">
        <thead><tr><th class="rank">#</th><th>Creator / Post</th><th class="r">Views</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>
  </div>
</section>
'''
    if show_gal:
        out += f'''
<section id="gallery">
  <div class="wrap">
    <div class="shead reveal"><span class="snum">{sec()}</span><h2 class="serif">Campaign in the wild</h2></div>
    <p class="sdesc reveal">{c.get('gallery_desc','')}</p>
    <div class="ggrid reveal" id="ggrid"></div>
  </div>
</section>
'''
    out += f'''
<footer class="foot">
  <div class="wrap">
    <div class="flock">{client}<span class="lx">&times;</span><img class="brandlogo bccofull" src="{A}/bcco_full.png" alt="Boring Copy Company"></div>
    <div class="fbrand serif">Boring Copy Company</div>
    <p>{c.get('footer_note','')}</p>
  </div>
</footer>

<script>
const DATA={json.dumps(data_js)};
const THUMBS={json.dumps(thumbs_js)};
const fN=n=>Math.round(n).toLocaleString('en-IN');
const fK=n=>n>=1e3?(n/1e3).toFixed(0)+'K':Math.round(n).toString();
const fM=n=>n>=1e6?(n/1e6).toFixed(n>=1e7?0:1).replace(/\\.0$/,'')+'M':fK(n);
function animateCount(el){{
  const target=parseFloat(el.dataset.count),fmt=el.dataset.fmt,dur=1500,t0=performance.now();
  function tick(now){{let p=Math.min((now-t0)/dur,1);p=1-Math.pow(1-p,3);const v=target*p;
    if(fmt==='m')el.textContent=fM(v);else if(fmt==='k')el.textContent=fK(v);else el.textContent=fN(v);
    if(p<1)requestAnimationFrame(tick);}}requestAnimationFrame(tick);}}
const io=new IntersectionObserver((es)=>{{es.forEach(e=>{{if(e.isIntersecting){{
  e.target.classList.add('in');
  e.target.querySelectorAll?.('[data-count]').forEach(c=>{{if(!c._done){{c._done=1;animateCount(c);}}}});
  if(e.target.dataset&&e.target.dataset.count&&!e.target._done){{e.target._done=1;animateCount(e.target);}}
  io.unobserve(e.target);}}}});}},{{threshold:.15}});
document.querySelectorAll('.reveal').forEach(el=>io.observe(el));
if(typeof Chart!=='undefined'){{Chart.defaults.font.family="Inter, sans-serif";Chart.defaults.color="#8C90A0";}}
const GRID="#242838";
const SHORT={json.dumps(spec.get("short_names", {}))};
const shortName=s=>SHORT[s]||s.replace(' & Recommendation','').replace(' Culture & Edit Pages',' Culture & Edit');
let charted=false;
function buildCharts(){{
  if(charted||typeof Chart==='undefined')return;charted=true;
  const cats=[...DATA.cats].sort((a,b)=>b.views-a.views);
  new Chart(document.getElementById('cViews'),{{type:'bar',
    data:{{labels:cats.map(c=>shortName(c.label)),datasets:[{{data:cats.map(c=>c.views),
      backgroundColor:cats.map((_,i)=>i===0?'#F0B84B':'#C8921F'),borderRadius:6,barThickness:20}}]}},
    options:{{indexAxis:'y',responsive:true,maintainAspectRatio:false,
      plugins:{{legend:{{display:false}},tooltip:{{callbacks:{{label:c=>' '+fN(c.raw)+' views'}}}}}},
      scales:{{x:{{grid:{{color:GRID}},ticks:{{callback:v=>v?fM(v):0}}}},y:{{grid:{{display:false}}}}}}}}}});
  const t=DATA.totals, mix=document.getElementById('cMix');
  if(mix) new Chart(mix,{{type:'doughnut',
    data:{{labels:['Likes','Shares','Saves','Comments'],
      datasets:[{{data:[t.likes,t.shares,t.saves,t.comments],
        backgroundColor:['#E7A935','#8C90A0','#C8921F','#54545E'],borderColor:"#12141E",borderWidth:3}}]}},
    options:{{responsive:true,maintainAspectRatio:false,cutout:'62%',
      plugins:{{legend:{{display:false}},
      tooltip:{{callbacks:{{label:c=>' '+c.label+': '+fN(c.raw)+' ('+(c.raw/t.eng*100).toFixed(1)+'%)'}}}}}}}}}});
}}
const cobs=new IntersectionObserver((es)=>{{es.forEach(e=>{{if(e.isIntersecting){{buildCharts();cobs.disconnect();}}}})}},{{threshold:.05}});
cobs.observe(document.getElementById('category'));
const esc=s=>String(s).replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]));
function fillCat(){{
  const tb=document.querySelector('#tCat tbody');
  [...DATA.cats].sort((a,b)=>b.views-a.views).forEach(c=>tb.insertAdjacentHTML('beforeend',
    `<tr><td class="nm">${{esc(c.label)}}</td><td class="r">${{c.deliv}}</td><td class="r">${{fN(c.views)}}</td><td class="r">${{fN(c.eng)}}</td></tr>`));
  const t=DATA.totals;
  tb.insertAdjacentHTML('beforeend',`<tr style="border-top:2px solid var(--gold)"><td class="nm" style="color:var(--gold-soft)">TOTAL</td><td class="r">${{fN(t.posts)}}</td><td class="r"><b>${{fN(t.views)}}</b></td><td class="r"><b>${{fN(t.eng)}}</b></td></tr>`);
}}
function postCell(p){{
  const t=p.thumb?THUMBS[p.thumb]:null;
  const inner=`<div class="nm">${{esc(p.name)}}</div><div class="ct">${{esc(shortName(p.cat))}} &middot; ER ${{p.er}}%</div>`;
  const img=t?`<img loading="lazy" src="${{t.src}}" alt="">`:`<span class="noth">&#9654;</span>`;
  return p.link?`<td><a class="pthumb" href="${{esc(p.link)}}" target="_blank" rel="noopener">${{img}}<div>${{inner}}</div></a></td>`:`<td><div class="pthumb">${{img}}<div>${{inner}}</div></div></td>`;
}}
function fillTop(){{
  const v=document.querySelector('#tViews tbody');
  DATA.topViews.forEach((p,i)=>v.insertAdjacentHTML('beforeend',`<tr><td class="rank">${{i+1}}</td>`+postCell(p)+`<td class="r">${{fN(p.views)}}</td></tr>`));
}}
function fillGallery(){{
  const g=document.getElementById('ggrid'); if(!g) return;
  Object.keys(THUMBS).forEach(k=>{{const u=THUMBS[k].uri;
    const inner=`<img loading="lazy" src="${{THUMBS[k].src}}" alt="">`;
    g.insertAdjacentHTML('beforeend',u?`<a class="gcell" href="${{esc(u)}}" target="_blank" rel="noopener">${{inner}}</a>`:`<div class="gcell">${{inner}}</div>`);}});
}}
fillCat();fillTop();fillGallery();
</script>
</body>
</html>'''
    return out
