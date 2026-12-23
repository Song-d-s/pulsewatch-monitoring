const $=id=>document.getElementById(id);
const services=["Checkout API","Storefront","Search API","Image delivery"];
let selected=0,step=0,incident=null,history=[],samples=[];
const days=()=>Number($("period").value);
const count=()=>days()*1440;
const failures=i=>history.filter(e=>e.id===i&&step-e.step<count()).length*2;
const uptime=i=>(100*(1-failures(i)/count())).toFixed(3)+"%";
function latency(i,t){
 const x=t+i*133;
 return Math.round([148,91,183,61][i]*(1+.12*Math.cos(x*.29)+.06*Math.sin(x*2.7)+.12*Math.sin(x*17)+(Math.cos(x*2.4)>.96?.48:0)));
}
function chart(){
 const i=selected;
 samples=Array.from({length:96},(_,j)=>latency(i,step-Math.round((95-j)*count()/95)));
 $("selected").textContent=services[i];
 $("start").textContent=days()===1?"24h ago":days()+"d ago";
 const avg=Math.round(samples.reduce((a,b)=>a+b)/samples.length);
 $("stats").innerHTML=[["Latest",incident===i?"503":samples.at(-1)+" ms"],["Uptime",uptime(i)],["Avg. latency",avg+" ms"]].map(([a,b])=>'<div><small>'+a+'</small><b>'+b+'</b></div>').join("");
 const points=samples.map((v,j)=>[j*960/95,142-v*.43].join(",")).join(" ");
 $("graph").innerHTML='<defs><linearGradient id="fill" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#20b88b" stop-opacity=".33"/><stop offset="1" stop-color="#20b88b" stop-opacity=".02"/></linearGradient></defs><path stroke="#d9e5e7" stroke-dasharray="5 4" d="M0 15H960 M0 65H960 M0 115H960"/><polygon points="0,144 '+points+' 960,144" fill="url(#fill)"/><polyline points="'+points+'" stroke="#078268" fill="none" stroke-width="3" vector-effect="non-scaling-stroke"/>';
 $("graph").setAttribute("aria-label","Response time ranges from "+Math.min(...samples)+" to "+Math.max(...samples)+" milliseconds");
}
function draw(){
 const pub=location.hash==="#status";
 for(const id of ["actions","detail"])$(id).hidden=pub;
 $("hint").textContent=pub?"Sample uptime":"Choose a service to inspect";
 $("heading").textContent=pub?"Public status":"Service overview";
 $(pub?"status":"dash").setAttribute("aria-current","page");
 $(pub?"dash":"status").removeAttribute("aria-current");
 $("simulate").textContent=incident===null?"Simulate outage":"Restore service";
 $("summary").className=incident===null?"":"bad";
 const message=incident===null?"All four services operational":services[incident]+" is down · Critical incident open";
 if($("summary").textContent!==message)$("summary").textContent=message;
 chart();
 const focused=document.activeElement?.dataset.service;
 $("services").replaceChildren();
 services.forEach((name,i)=>{
  const down=incident===i;
  const row=document.createElement(pub?"div":"button");row.className="row";row.dataset.service=i;
  const bars=Array.from({length:30},(_,j)=>'<i class="'+(history.some(e=>e.id===i&&Math.floor((step-e.step)*30/count())===29-j)?"off":"")+'"></i>').join("");
  row.innerHTML='<strong>'+name+'</strong><span class="'+(down?"bad":"tag")+'">'+(down?"Down":"Up")+'</span><div class="ticks" aria-hidden="true">'+bars+'</div><span>'+uptime(i)+'</span>'+(pub?"":'<span>'+(down?"HTTP 503":latency(i,step)+" ms")+'</span>');
  if(!pub){row.setAttribute("aria-pressed",selected===i);row.onclick=()=>{selected=i;draw()}}
  $("services").append(row);
  if(!pub&&String(i)===focused)row.focus({preventScroll:true});
 });
 $("events").innerHTML=history.length?history.slice(0,8).map(e=>'<div class="row"><strong>'+services[e.id]+'</strong><span class="'+(e.closed?"tag":"bad")+'">'+(e.closed?"Resolved":"Critical")+'</span><small>'+e.time+' · Two failed checks'+(e.closed?" · Recovered "+e.closed:"")+'</small></div>').join(""):'<div class="row">No incidents recorded in this demo session.</div>';
}
const clock=()=>new Date().toLocaleTimeString();
$("simulate").onclick=()=>{
 if(incident===null){incident=selected;history.unshift({id:selected,step,time:clock()})}
 else{history[0].closed=clock();incident=null}
 draw();
};
$("reset").onclick=()=>{selected=step=0;incident=null;history=[];$("period").value="1";draw()};
$("period").onchange=draw;
$("graph").onpointermove=e=>{
 const j=Math.min(95,Math.max(0,Math.round(e.offsetX*95/$("graph").getBoundingClientRect().width)));
 $("reading").textContent=samples[j]+" ms · "+Math.round((95-j)*count()/95)+" min ago";
};
$("graph").onpointerleave=()=>$("reading").textContent="Hover over the chart for details";
window.onhashchange=draw;
draw();
setInterval(()=>{if(!document.hidden&&!$("services").contains(document.activeElement)){step++;draw()}},8000);

