// Only the current loopback page is fetched. No remote dependencies.
(() => {
  if (!document.querySelector("#market")) return;
  let count = 70, offset = 0, resize;
  const wat = new Intl.DateTimeFormat("en-GB", {
    timeZone:"Africa/Lagos", day:"2-digit", month:"short", hour:"2-digit", minute:"2-digit"
  });
  function chart() {
    resize?.disconnect();
    const box = document.getElementById("chart");
    if (!box) return;
    const rows = JSON.parse(box.dataset.bars);
    const step = Number(box.dataset.step);
    const canvas = box.querySelector("canvas"), ctx = canvas.getContext("2d");
    const output = box.querySelector("output");
    let cursor = null;
    function draw() {
      const w = canvas.clientWidth, h = canvas.clientHeight, ratio = window.devicePixelRatio || 1;
      canvas.width = w*ratio;
      canvas.height = h*ratio;
      ctx.scale(ratio, ratio);
      const styles = getComputedStyle(canvas);
      const color = name => styles.getPropertyValue("--"+name).trim();
      const end = rows[rows.length-1][0]-offset*step;
      const start = end-(count-1)*step;
      const bars = rows.filter(r => r[0]>=start && r[0]<=end);
      if (!bars.length) {
        output.textContent = "No observations here. Use the right arrow to return.";
        return;
      }
      const width = (w-80)/count, high = Math.max(...bars.map(r=>+r[2]));
      const low = Math.min(...bars.map(r=>+r[3])), range = high-low || high*.01;
      const volume = Math.max(...bars.map(r=>+r[5])) || 1;
      const y = p => 14+(high-p)/range*(h*.65-20);
      function line(x,a,b,c,stroke) {
        ctx.strokeStyle = stroke;
        ctx.beginPath(); ctx.moveTo(x,a); ctx.lineTo(b,c); ctx.stroke();
      }
      ctx.fillStyle = color("muted");
      ctx.font = "11px Segoe UI, sans-serif";
      for (let j=0; j<=4; j++) {
        const p=high-(high-low)*j/4;
        line(0,y(p),w-80,y(p),color("line"));
        ctx.fillText(String(+p.toPrecision(7)),w-75,y(p)+4);
      }
      ctx.fillText(wat.format(start),0,h-6);
      ctx.fillText(wat.format(end),w-105,h-6);
      for (const [t,o,hi,lo,c,v,closed] of bars) {
        const x=((t-start)/step+.5)*width, size=Math.max(1,width*.67);
        ctx.fillStyle=+c>=+o ? color("up") : color("down");
        line(x,y(hi),x,y(lo),ctx.fillStyle);
        const top=Math.min(y(o),y(c)), body=Math.max(1,Math.abs(y(o)-y(c)));
        if (closed) ctx.fillRect(x-size/2,top,size,body);
        else ctx.strokeRect(x-size/2,top,size,body);
        ctx.globalAlpha=.45;
        if (v!==null) ctx.fillRect(x-size/2,h-26,size,-h*.2*v/volume);
        ctx.globalAlpha=1;
      }
      const t = cursor===null ? bars.at(-1)[0] : start+Math.floor(cursor/width)*step;
      const r = bars.find(row=>row[0]===t);
      if (!r) { output.textContent="No candle at this interval"; return; }
      const x=((t-start)/step+.5)*width;
      ctx.setLineDash([3,4]);
      line(x,0,x,h-24,color("muted"));
      line(0,y(r[4]),w-80,y(r[4]),color("muted"));
      output.textContent = wat.format(t)+" WAT · "+(r[6]?"Closed":"Unconfirmed")+
        " · O "+r[1]+" H "+r[2]+" L "+r[3]+" C "+r[4]+" · Vol "+(r[5]??"—");
    }
    function zoom(delta) {
      count = Math.min(300,Math.max(12,count-delta*12));
      cursor=null; draw();
    }
    for (const b of box.querySelectorAll("button")) b.onclick=()=>zoom(Number(b.dataset.scale));
    canvas.onpointermove=e=>{ cursor=e.offsetX; draw(); };
    canvas.onpointerleave=()=>{ cursor=null; draw(); };
    canvas.onkeydown=e=>{
      if (e.key==="+" || e.key==="-") zoom(e.key==="+" ? 1 : -1);
      if (["ArrowRight","ArrowLeft"].includes(e.key)) {
        e.preventDefault();
        offset=Math.min((rows.at(-1)[0]-rows[0][0])/step,Math.max(0,offset+(e.key==="ArrowLeft"?1:-1)));
        cursor=null; draw();
      }
    };
    resize=new ResizeObserver(draw);
    resize.observe(canvas);
    draw();
  }
  chart();
  let loaded=performance.now();
  function freshness(){
    const node=document.querySelector("[data-valid-ms]");
    if (!node) return;
    const left=Math.floor((Number(node.dataset.validMs)-performance.now()+loaded)/1000);
    node.textContent=left>0 ? "About "+left+"s left · A new scan requires fresh approval." : "Expired · Waiting for fresh evidence";
    if(left<=0){node.closest("form").querySelector("button").disabled=true;}
  }
  freshness(); setInterval(freshness,500);
  let busy=false, dirty=false;
  document.addEventListener("input",e=>{ if(e.target.closest(".filters")) dirty=true; });
  setInterval(async () => {
    if (busy || document.hidden) return;
    busy=true;
    const old=document.querySelector("#market");
    const status=document.querySelector("#refresh-state");
    try {
      const url=new URL(location.href);
      url.searchParams.set("poll","1");
      const res=await fetch(url,{mode:"same-origin",redirect:"error",cache:"no-store"});
      if (res.status===401) { location.replace("/login"); return; }
      if (!res.ok) throw Error();
      const page=new DOMParser().parseFromString(await res.text(),"text/html");
      const next=page.querySelector("#market");
      if (!next) throw Error();
      const scroll=old.querySelector(".scroll");
      const active=document.activeElement;
      if (old.querySelector(".filters:focus-within") || old.querySelector(".prices:focus-within")) {
        status.textContent="Updates paused while editing or navigating";
        return;
      }
      if (dirty) {
        next.querySelector(".filters").replaceWith(old.querySelector(".filters"));
      }
      const top=scroll?.scrollTop, left=scroll?.scrollLeft;
      const focus=old.contains(active) ? [...old.querySelectorAll("button,a,canvas")].indexOf(active) : -1;
      const expanded=new Set([...old.querySelectorAll("details[data-feed][open]")].map(el=>el.dataset.feed));
      next.querySelectorAll("details[data-feed]").forEach(el=>{el.open=expanded.has(el.dataset.feed);});
      old.replaceWith(next);
      loaded=performance.now(); freshness();
      next.querySelector(".scroll")?.scrollTo(left,top);
      chart();
      if (focus>=0) next.querySelectorAll("button,a,canvas")[focus]?.focus({preventScroll:true});
      else if (next.contains(active)) active.focus({preventScroll:true});
    } catch {
      status.textContent="Refresh failed · showing saved snapshot";
    } finally { busy=false; }
  },20000);
})();
