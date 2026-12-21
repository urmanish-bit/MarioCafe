from pathlib import Path
from datetime import datetime, date
import sqlite3, csv, io, os
from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

BASE=Path(__file__).resolve().parent.parent
(DATA:=BASE/"data").mkdir(exist_ok=True)
# Vercel serverless functions have a read-only project filesystem.
# /tmp is writable but ephemeral and is not durable storage.
DB=Path(os.environ.get("DATABASE_PATH", "/tmp/marioz_cafe.db" if os.environ.get("VERCEL") else str(DATA/"cafe.db")))
app=FastAPI(title="Marioz Cafe Dashboard")
app.mount("/static",StaticFiles(directory=str(BASE/"app"/"static")),name="static")
templates=Jinja2Templates(directory=str(BASE/"app"/"templates"))

def db():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c

def init():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS menu(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT UNIQUE,category TEXT,price REAL,stock REAL,low_stock REAL,active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY AUTOINCREMENT,created_at TEXT,order_type TEXT,customer TEXT,item_id INTEGER,item_name TEXT,qty REAL,unit_price REAL,total REAL,payment_mode TEXT,status TEXT);
        CREATE TABLE IF NOT EXISTS stock_moves(id INTEGER PRIMARY KEY AUTOINCREMENT,created_at TEXT,item_id INTEGER,item_name TEXT,move_type TEXT,qty REAL,unit_cost REAL,notes TEXT);
        CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY AUTOINCREMENT,entry_date TEXT,category TEXT,description TEXT,amount REAL,payment_mode TEXT);
        CREATE TABLE IF NOT EXISTS staff(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT,role TEXT,phone TEXT,monthly_salary REAL,active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS attendance(id INTEGER PRIMARY KEY AUTOINCREMENT,entry_date TEXT,staff_id INTEGER,staff_name TEXT,status TEXT,hours REAL,notes TEXT);
        """)
        if c.execute("SELECT COUNT(*) FROM menu").fetchone()[0]==0:
            seed=[
            ("Margherita Pizza","Pizza",199,20,5),("Farmhouse Pizza","Pizza",279,20,5),
            ("Veg Burger","Burger",99,25,5),("Grilled Sandwich","Sandwich",119,20,5),
            ("White Sauce Pasta","Pasta",179,15,4),("Veg Momos","Momos",99,20,5),
            ("French Fries","Sides",89,20,5),("Cold Coffee","Beverages",99,20,5)]
            c.executemany("INSERT INTO menu(name,category,price,stock,low_stock) VALUES(?,?,?,?,?)",seed)
init()

def scalar(sql,args=()):
    with db() as c: return c.execute(sql,args).fetchone()[0]
def today(): return date.today().isoformat()
def get_menu(active=True):
    with db() as c:
        q="SELECT * FROM menu"+(" WHERE active=1" if active else "")+" ORDER BY category,name"
        return c.execute(q).fetchall()
def dashboard():
    d=today()
    with db() as c:
        sales=c.execute("SELECT COALESCE(SUM(total),0) FROM orders WHERE substr(created_at,1,10)=? AND status!='Cancelled'",(d,)).fetchone()[0]
        count=c.execute("SELECT COUNT(*) FROM orders WHERE substr(created_at,1,10)=? AND status!='Cancelled'",(d,)).fetchone()[0]
        exp=c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE entry_date=?",(d,)).fetchone()[0]
        low=c.execute("SELECT COUNT(*) FROM menu WHERE active=1 AND stock<=low_stock").fetchone()[0]
        stock=c.execute("SELECT * FROM menu WHERE active=1 AND stock<=low_stock ORDER BY stock").fetchall()
        recent=c.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 8").fetchall()
    return dict(sales=sales,count=count,expenses=exp,net=sales-exp,low=low,low_items=stock,recent=recent)

@app.get("/",response_class=HTMLResponse)
def home(request:Request):
    return templates.TemplateResponse("index.html",{"request":request,"dash":dashboard(),"active":"dashboard","today":today()})

@app.get("/orders",response_class=HTMLResponse)
def orders_page(request:Request):
    with db() as c: rows=c.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 100").fetchall()
    return templates.TemplateResponse("orders.html",{"request":request,"menu":get_menu(),"rows":rows,"active":"orders","today":today()})

@app.post("/orders/add")
def add_order(order_type:str=Form(...),customer:str=Form(""),item_id:int=Form(...),qty:float=Form(...),payment_mode:str=Form(...)):
    with db() as c:
        item=c.execute("SELECT * FROM menu WHERE id=? AND active=1",(item_id,)).fetchone()
        if not item or qty<=0: return RedirectResponse("/orders",303)
        total=round(float(item["price"])*qty,2)
        c.execute("INSERT INTO orders(created_at,order_type,customer,item_id,item_name,qty,unit_price,total,payment_mode,status) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (datetime.now().isoformat(timespec="seconds"),order_type,customer,item_id,item["name"],qty,item["price"],total,payment_mode,"Completed"))
        c.execute("UPDATE menu SET stock=MAX(0,stock-?) WHERE id=?",(qty,item_id))
        c.execute("INSERT INTO stock_moves(created_at,item_id,item_name,move_type,qty,unit_cost,notes) VALUES(?,?,?,?,?,?,?)",
        (datetime.now().isoformat(timespec="seconds"),item_id,item["name"],"Sale",-qty,0,"Auto deduction from order"))
    return RedirectResponse("/orders",303)

@app.get("/menu",response_class=HTMLResponse)
def menu_page(request:Request):
    return templates.TemplateResponse("menu.html",{"request":request,"items":get_menu(False),"active":"menu"})
@app.post("/menu/add")
def menu_add(name:str=Form(...),category:str=Form(...),price:float=Form(...),stock:float=Form(0),low_stock:float=Form(5)):
    with db() as c:
        c.execute("INSERT OR IGNORE INTO menu(name,category,price,stock,low_stock) VALUES(?,?,?,?,?)",(name,category,price,stock,low_stock))
    return RedirectResponse("/menu",303)
@app.post("/menu/{item_id}/toggle")
def menu_toggle(item_id:int):
    with db() as c:c.execute("UPDATE menu SET active=1-active WHERE id=?",(item_id,))
    return RedirectResponse("/menu",303)

@app.get("/stock",response_class=HTMLResponse)
def stock_page(request:Request):
    with db() as c: moves=c.execute("SELECT * FROM stock_moves ORDER BY id DESC LIMIT 100").fetchall()
    return templates.TemplateResponse("stock.html",{"request":request,"items":get_menu(False),"moves":moves,"active":"stock","today":today()})
@app.post("/stock/add")
def stock_add(item_id:int=Form(...),move_type:str=Form(...),qty:float=Form(...),unit_cost:float=Form(0),notes:str=Form("")):
    if qty<=0:return RedirectResponse("/stock",303)
    with db() as c:
        item=c.execute("SELECT * FROM menu WHERE id=?",(item_id,)).fetchone()
        if item:
            delta=qty if move_type in ("Purchase","Adjustment +") else -qty
            c.execute("UPDATE menu SET stock=MAX(0,stock+?) WHERE id=?",(delta,item_id))
            c.execute("INSERT INTO stock_moves(created_at,item_id,item_name,move_type,qty,unit_cost,notes) VALUES(?,?,?,?,?,?,?)",
            (datetime.now().isoformat(timespec="seconds"),item_id,item["name"],move_type,delta,unit_cost,notes))
    return RedirectResponse("/stock",303)

@app.get("/expenses",response_class=HTMLResponse)
def expenses_page(request:Request):
    with db() as c: rows=c.execute("SELECT * FROM expenses ORDER BY id DESC LIMIT 100").fetchall()
    return templates.TemplateResponse("expenses.html",{"request":request,"rows":rows,"active":"expenses","today":today()})
@app.post("/expenses/add")
def expense_add(entry_date:str=Form(...),category:str=Form(...),description:str=Form(""),amount:float=Form(...),payment_mode:str=Form(...)):
    if amount>0:
        with db() as c:c.execute("INSERT INTO expenses(entry_date,category,description,amount,payment_mode) VALUES(?,?,?,?,?)",(entry_date,category,description,amount,payment_mode))
    return RedirectResponse("/expenses",303)

@app.get("/staff",response_class=HTMLResponse)
def staff_page(request:Request):
    with db() as c:
        staff=c.execute("SELECT * FROM staff ORDER BY active DESC,name").fetchall()
        att=c.execute("SELECT * FROM attendance ORDER BY id DESC LIMIT 60").fetchall()
    return templates.TemplateResponse("staff.html",{"request":request,"staff":staff,"att":att,"active":"staff","today":today()})
@app.post("/staff/add")
def staff_add(name:str=Form(...),role:str=Form(...),phone:str=Form(""),monthly_salary:float=Form(0)):
    with db() as c:c.execute("INSERT INTO staff(name,role,phone,monthly_salary) VALUES(?,?,?,?)",(name,role,phone,monthly_salary))
    return RedirectResponse("/staff",303)
@app.post("/attendance/add")
def attendance_add(entry_date:str=Form(...),staff_id:int=Form(...),status:str=Form(...),hours:float=Form(0),notes:str=Form("")):
    with db() as c:
        s=c.execute("SELECT name FROM staff WHERE id=?",(staff_id,)).fetchone()
        if s:c.execute("INSERT INTO attendance(entry_date,staff_id,staff_name,status,hours,notes) VALUES(?,?,?,?,?,?)",(entry_date,staff_id,s["name"],status,hours,notes))
    return RedirectResponse("/staff",303)

@app.get("/closing",response_class=HTMLResponse)
def closing_page(request:Request,day:str|None=None):
    day=day or today()
    with db() as c:
        sales=c.execute("SELECT COALESCE(SUM(total),0) FROM orders WHERE substr(created_at,1,10)=? AND status!='Cancelled'",(day,)).fetchone()[0]
        n=c.execute("SELECT COUNT(*) FROM orders WHERE substr(created_at,1,10)=? AND status!='Cancelled'",(day,)).fetchone()[0]
        exp=c.execute("SELECT COALESCE(SUM(amount),0) FROM expenses WHERE entry_date=?",(day,)).fetchone()[0]
        bypay=c.execute("SELECT payment_mode,SUM(total) total FROM orders WHERE substr(created_at,1,10)=? AND status!='Cancelled' GROUP BY payment_mode",(day,)).fetchall()
        bytype=c.execute("SELECT order_type,COUNT(*) n,SUM(total) total FROM orders WHERE substr(created_at,1,10)=? AND status!='Cancelled' GROUP BY order_type",(day,)).fetchall()
    return templates.TemplateResponse("closing.html",{"request":request,"day":day,"sales":sales,"n":n,"exp":exp,"net":sales-exp,"bypay":bypay,"bytype":bytype,"active":"closing"})

@app.get("/export/{kind}")
def export(kind:str):
    tables={"orders":("orders",),"menu":("menu",),"stock":("stock_moves",),"expenses":("expenses",),"attendance":("attendance",)}
    if kind not in tables:return RedirectResponse("/",303)
    with db() as c:
        cur=c.execute("SELECT * FROM "+tables[kind][0]); headers=[x[0] for x in cur.description]; rows=cur.fetchall()
    s=io.StringIO(); w=csv.writer(s);w.writerow(headers);w.writerows([tuple(r) for r in rows])
    return StreamingResponse(io.BytesIO(s.getvalue().encode("utf-8-sig")),media_type="text/csv",headers={"Content-Disposition":f'attachment; filename="cafe_{kind}.csv"'})
