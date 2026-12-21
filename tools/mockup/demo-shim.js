/* Демо-макет: сервер не нужен. Запросы к API отвечают заглушкой, формы не отправляются. */
(function(){
  var favs=new Set(__FAVS__), watch=new Set(), CATS=__CATS__;
  try{var s=JSON.parse(sessionStorage.getItem("demo:favs")); if(s) favs=new Set(s);}catch(e){}
  var real=window.fetch.bind(window);
  function j(o,st){return Promise.resolve(new Response(JSON.stringify(o),{status:st||200,headers:{"Content-Type":"application/json"}}));}
  window.fetch=function(u,o){
    var url=typeof u==="string"?u:u.url;
    if(/^(static\/|\.\.?\/|blob:|data:)/.test(url)||url.indexOf("/static/")>=0) return real(u,o);
    var m=url.match(/\/favorites\/([\w-]+)$/);
    if(m){var what=o&&o.body&&String(o.body).indexOf("watch")>=0?"watch":"fav", set=what==="watch"?watch:favs;
      set.has(m[1])?set.delete(m[1]):set.add(m[1]);
      try{sessionStorage.setItem("demo:favs",JSON.stringify([...favs]));}catch(e){}
      return j({fav:favs.has(m[1]),watch:watch.has(m[1])});}
    if(/\/map\/points/.test(url)) return j(__POINTS__);
    if(/poll/.test(url)) return j({messages:[]});
    if(/\/call/.test(url)) return j({signals:[],ice:[]});
    return j({ok:true,ids:[]});
  };
  function toast(t){var d=document.createElement("div");d.textContent=t;
    d.style.cssText="position:fixed;left:50%;bottom:90px;transform:translateX(-50%);z-index:9999;background:#0b1530;color:#fff;padding:10px 16px;border-radius:12px;font:500 14px system-ui;box-shadow:0 10px 30px rgba(0,0,0,.3);max-width:90vw;text-align:center";
    document.body.appendChild(d);setTimeout(function(){d.remove()},2200);}
  window.__demoToast=toast;
  addEventListener("submit",function(e){
    var f=e.target, a=f.getAttribute("action")||location.pathname.split("/").pop();
    if(f.hasAttribute("data-chat-form")) {
      e.preventDefault(); e.stopImmediatePropagation();
      var area=f.querySelector("textarea,input[name=text]"); var txt=area&&area.value.trim(); if(!txt) return;
      var last=[].slice.call(document.querySelectorAll(".msg--mine")).pop();
      if(last){var c=last.cloneNode(true); c.removeAttribute("id"); var d=c.querySelector("details"); if(d) d.remove(); c.querySelector("p").textContent=txt; var tm=c.querySelector("time"); if(tm) tm.textContent="сейчас · отправлено"; var box=document.querySelector(".chat__msgs")||last.parentNode; box.appendChild(c); box.scrollTop=box.scrollHeight;}
      area.value=""; return;
    }
    e.preventDefault(); e.stopImmediatePropagation();
    if((f.method||"get").toLowerCase()==="get" && a && a!=="#"){
      // a catalog search or filter: open the exported page of the chosen category or direction
      var kk=/--kk\.html$/.test(location.pathname), base=a.replace(/(--kk)?\.html$/,"");
      if(base==="catalog"){ var c=f.elements.category&&f.elements.category.value, d=f.elements.direction&&f.elements.direction.value, k=c||d;
        if(k && CATS.indexOf(k)>=0) base="catalog-"+k; }
      location.href=base+(kk?"--kk":"")+".html"; return; }
    var map={"login.html":"profile.html","post.html":"profile.html"};
    if(map[a]){ location.href=map[a]; return; }
    toast("Демо-макет: действие показано без отправки");
  },true);
  addEventListener("click",function(e){var l=e.target.closest&&e.target.closest('[data-demo-off]'); if(l){e.preventDefault(); toast("Демо-макет: этот раздел не входит в показ");}},true);
})();
