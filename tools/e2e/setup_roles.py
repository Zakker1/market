"""Creates people and things in every state; prints JSON with pages per role."""
import json,sys,httpx,re,io
from PIL import Image
B=sys.argv[1]
def who(phone,**kw):
    c=httpx.Client(base_url=B+"/api/v1",timeout=30)
    assert c.post("/auth/start",json={"phone":phone}).status_code==200
    r=c.post("/auth/verify",json={"phone":phone,"code":"1234","accept_terms":True}); d=r.json()
    assert r.status_code==200,d
    c.headers["Authorization"]="Bearer "+d["token"]; c.token=d["token"]; c.me=d["account"]
    if kw: print(c.patch("/profile/me",json=kw).status_code,file=sys.stderr)
    return c
def ok(r,*a):
    if r.status_code>=400: print("SETUP",r.request.method,r.request.url.path,r.status_code,r.text[:200],file=sys.stderr)
    try: return r.json()
    except Exception: return {}
S=who("+77051110001",name="Продавец Тест",city="Алматы",seller_type="business")
Bu=who("+77051110002",name="Покупатель Тест",city="Алматы")
X=who("+77051110003",name="Третий Тест",city="Астана")
A=who("+77010000001",name="Админ",city="Алматы")
b=io.BytesIO(); Image.effect_noise((900,700),60).convert("RGB").save(b,"JPEG"); J=b.getvalue()
L={}
def mk(k,c=S,**kw):
    d=dict(title="",description="Проверочный товар в хорошем состоянии, самовывоз.",category="phones",price=100000,city="Алматы",direction="sale",delivery=True); d.update(kw)
    r=ok(c.post("/listings",json=d)); L[k]=r.get("id"); return L[k]
NAMES=dict(active="Смартфон Сокол 1",reserved="Смартфон Берёза 2",sold="Смартфон Гранит 3",archived="Смартфон Комета 4",multi="Набор посуды Янтарь")
E=who("+77051110004",name="Второй продавец",city="Алматы")
mk("active",title="Смартфон Сокол чёрный",attributes={"Бренд":"Samsung","Память":"256 ГБ"}); mk("reserved",title="Планшет Берёза белый",category="tablets"); mk("sold",title="Ноутбук Гранит",category="laptops"); mk("archived",title="Колонка Комета",category="audio")
mk("draft",title="Монитор Маяк",category="monitors",draft=True)
mk("multi",c=E,title="Набор посуды Янтарь",category="furniture",items=[{"title":"Тарелка","price":1000},{"title":"Чашка","price":500}])
mk("daily",c=E,title="Квартира посуточно Океан",category="apartments",price=15000,attributes={"Тип сделки":"Посуточно","Комнат":"2","Площадь, м²":"50","Спальных мест":"4"})
mk("flat",c=E,title="Квартира на продажу Рубин",category="apartments",price=30000000,attributes={"Тип сделки":"Продажа","Комнат":"2","Площадь, м²":"50"})
mk("car",c=E,title="Toyota Camry 2018 белая",category="cars",price=12000000,attributes={"Марка":"Toyota","Модель":"Camry","Год":"2018","VIN":"JTNB11HK103000001"})
mk("buyreq",c=Bu,title="Куплю велосипед Парус",category="phones",direction="buy",price=50000)
mk("exch",c=Bu,title="Меняю приставку Вулкан",category="gaming",direction="exchange",price=0,exchange_for="Ноутбук")
mk("bad",c=X,title="Продам поддельные документы, паспорт",description="Паспорта и права на заказ, предоплата на карту 4400430012345678",category="phones")
for k in ("active","reserved","multi"):
    c=E if k=="multi" else S
    for i in range(2): ok(c.post(f"/listings/{L[k]}/photos",files={"file":("a.jpg",J,"image/jpeg")}))
ok(S.patch(f"/listings/{L['reserved']}/status",json={"status":"reserved"})); ok(S.patch(f"/listings/{L['sold']}/status",json={"status":"sold"}))
ok(S.patch(f"/listings/{L['archived']}/status",json={"status":"sold"})); ok(S.patch(f"/listings/{L['archived']}/status",json={"status":"archived"}))
# goods for orders
O={}
def order(k,seller,stage,cat="phones"):
    lid=mk("o_"+k,c=seller,title={"await":"Фонарь Кедр","paid":"Чайник Топаз","shipped":"Лампа Сапфир","done":"Часы Метеор","disp":"Рюкзак Ураган","disp2":"Зонт Аметист"}[k],category=cat,price=20000)
    o=ok(Bu.post("/orders",json={"listing_id":lid,"remote":True})); oid=o.get("id"); O[k]=oid
    if stage>=1:
        p=ok(Bu.post(f"/orders/{oid}/pay")); pid=p.get("payment_id") or p.get("id") or p.get("payment",{}).get("id")
        pid=ok(Bu.get(f"/orders/{oid}")).get("payment_id") or pid
        ok(Bu.post(f"/payments/{pid}/test-answer",json={"answer":"pay"}))
    if stage>=2: ok(seller.post(f"/orders/{oid}/ship",json={"tracking":"KZ123"}))
    if stage==3:
        n=json.dumps(Bu.get("/notifications").json(),ensure_ascii=False); code=re.search(r"Код получения: ([\d ]+)",n); ok(Bu.post(f"/orders/{oid}/receive",json={"code":code.group(1).strip()}))
    if stage==4: ok(Bu.post(f"/orders/{oid}/dispute",json={"text":"Товар пришёл сломанный","reason":"damaged"}))
    return oid
F=who("+77051110005",name="Третий продавец",city="Алматы"); G=who("+77051110006",name="Четвёртый",city="Алматы")
order("await",F,0,"garden"if 0 else "phones"); order("paid",F,1); order("shipped",F,2); order("done",F,3); order("disp",G,4) ; order("disp2",G,4)
ch=ok(Bu.post("/chats",json={"listing_id":L["active"],"text":"Здравствуйте, ещё актуально?"})); cid=ch.get("id")
ok(Bu.post("/chats/offer",json={"listing_id":L["active"],"price":90000}))
ok(S.post(f"/chats/{cid}/messages",json={"text":"Да, актуально"})); ok(Bu.post(f"/chats/{cid}/messages",json={"text":"Переведите предоплату на карту, скину код из смс"}))
ok(Bu.put(f"/favorites/{L['active']}",json={"watch":True})); ok(Bu.put(f"/favorites/{L['multi']}",json={}))
t=ok(Bu.post("/tasks",json={"name":"Смартфон до 200к","params":{"text":"смартфон до 200 000","category":"phones","keywords":["смартфон"],"budget_max":200000}})); tid=t.get("id")
ok(Bu.get(f"/listings/{L['active']}")); ok(X.post(f"/listings/{L['active']}/report",json={"reason":"fraud","text":"Подозрительно"}))
ok(S.post("/trust/business",json={"company":"ТОО Тест","bin":"990140001005","text":"док"})); ok(S.post("/identity",json={"method":"manual"}))
ok(X.post("/feedback",json={"kind":"idea","text":"Добавьте больше фото"}))
pay=ok(Bu.get("/payments")); pid=pay[0]["id"] if isinstance(pay,list) and pay else None
l=lambda k:f"/listing/{L[k]}"; o=lambda k:f"/order/{O[k]}"
out={"tokens":{"guest":None,"buyer":Bu.token,"seller":S.token,"seller2":F.token,"seller3":E.token,"seller4":G.token,"admin":A.token,"bad":X.token},
"pages":{"guest":["/help","/","/catalog","/catalog?q=смартфон","/catalog?category=cars","/catalog?category=apartments","/map","/bot","/bot?q=Ищу смартфон до 200 000","/photo-search","/login","/compare?ids="+L["active"]+","+L["reserved"],"/feedback","/account-deletion","/legal/terms",l("active"),l("daily"),l("flat"),l("car"),l("multi"),l("buyreq"),l("exch"),"/favorites","/user/"+S.me["id"],"/access","/offline","/no-such-page"],
"buyer":["/help","/","/catalog?category=phones","/bot?q=Ищу смартфон до 200 000",l("active"),l("daily"),l("multi"),l("flat"),l("car"),"/favorites","/history","/tasks","/tasks/"+str(tid),"/chats",f"/chats/{cid}","/notifications","/orders",o("await"),o("paid"),o("shipped"),o("done"),o("disp"),"/access",f"/access/receipt/{pid}","/post","/profile","/security",l("buyreq"),l("exch"),"/user/"+S.me["id"],"/compare?ids="+L["active"]+","+L["reserved"],"/buy/"+L["reserved"]],
"seller":["/profile",l("active"),l("reserved"),l("sold"),l("archived"),l("draft"),l("active")+"/edit",l("draft")+"/edit",f"/chats/{cid}","/orders","/user/"+S.me["id"],l("active")+"/qr","/notifications","/access"],
"seller2":[o("await"),o("paid"),o("shipped"),o("done"),"/profile"],"seller3":[l("multi"),l("daily"),l("flat"),l("car")],"seller4":[o("disp")],"bad":[l("bad"),"/profile"],
"admin":["/admin","/moderation",l("active"),"/admin?tab=users","/admin?tab=orders","/admin?tab=audit","/admin?tab=categories","/admin?tab=dicts","/admin?tab=dicts&slug=phones","/admin?tab=analytics"]}}
json.dump(out,open(sys.argv[2],"w"),ensure_ascii=False,indent=1); print(json.dumps(out["pages"]["admin"]),L,O)
