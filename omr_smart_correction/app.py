import os, io, json, sqlite3, uuid
from datetime import datetime
from pathlib import Path
import cv2
import numpy as np
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from openpyxl import Workbook

APP_DIR=Path(__file__).parent
DATA=APP_DIR/"data"
UPLOADS=DATA/"uploads"
DATA.mkdir(exist_ok=True); UPLOADS.mkdir(exist_ok=True)
DB=DATA/"omr.db"
app=FastAPI(title="OMR Smart Correction")
app.mount("/static", StaticFiles(directory=APP_DIR/"static"), name="static")

def conn():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c
def init_db():
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS exams(id TEXT PRIMARY KEY,name TEXT,subject TEXT,class_name TEXT,total INTEGER,created TEXT);
        CREATE TABLE IF NOT EXISTS answer_keys(exam_id TEXT, q INTEGER, answer TEXT, PRIMARY KEY(exam_id,q));
        CREATE TABLE IF NOT EXISTS results(id TEXT PRIMARY KEY,exam_id TEXT,student_no TEXT,student_name TEXT,filename TEXT,answers TEXT,correct INTEGER,wrong INTEGER,blank INTEGER,score REAL,status TEXT,created TEXT);
        """)
init_db()

@app.get("/", response_class=HTMLResponse)
def home():
    return (APP_DIR/"static"/"index.html").read_text(encoding="utf-8")

@app.get("/api/exams")
def exams():
    with conn() as c:
        return [dict(x) for x in c.execute("SELECT * FROM exams ORDER BY created DESC")]

@app.post("/api/exams")
def create_exam(data:dict):
    exam_id=str(uuid.uuid4())[:8]
    total=max(1,min(200,int(data.get("total",50))))
    with conn() as c:
        c.execute("INSERT INTO exams VALUES(?,?,?,?,?,?)",(exam_id,data.get("name","Ujian Baru"),data.get("subject",""),data.get("class_name",""),total,datetime.now().isoformat(timespec="seconds")))
    return {"id":exam_id}

@app.get("/api/exams/{exam_id}")
def exam_detail(exam_id:str):
    with conn() as c:
        e=c.execute("SELECT * FROM exams WHERE id=?",(exam_id,)).fetchone()
        if not e: raise HTTPException(404,"Ujian tidak ditemukan")
        key={str(r["q"]):r["answer"] for r in c.execute("SELECT q,answer FROM answer_keys WHERE exam_id=?",(exam_id,))}
        return {"exam":dict(e),"key":key}

@app.post("/api/exams/{exam_id}/key")
def save_key(exam_id:str,data:dict):
    with conn() as c:
        e=c.execute("SELECT total FROM exams WHERE id=?",(exam_id,)).fetchone()
        if not e: raise HTTPException(404,"Ujian tidak ditemukan")
        c.execute("DELETE FROM answer_keys WHERE exam_id=?",(exam_id,))
        for q in range(1,int(e["total"])+1):
            a=str(data.get(str(q),"")).upper()
            if a in ["A","B","C","D"]: c.execute("INSERT INTO answer_keys VALUES(?,?,?)",(exam_id,q,a))
    return {"saved":True}

def order_points(pts):
    pts=np.array(pts,dtype="float32")
    s=pts.sum(axis=1); d=np.diff(pts,axis=1).reshape(-1)
    return np.array([pts[np.argmin(s)],pts[np.argmin(d)],pts[np.argmax(s)],pts[np.argmax(d)]],dtype="float32")

def find_page(img):
    # Try all orientations; choose largest plausible page quadrilateral.
    best=None
    for k in range(4):
        rot=np.rot90(img,k).copy()
        h,w=rot.shape[:2]
        gray=cv2.cvtColor(rot,cv2.COLOR_BGR2GRAY)
        blur=cv2.GaussianBlur(gray,(5,5),0)
        edges=cv2.Canny(blur,35,110)
        edges=cv2.dilate(edges,np.ones((3,3),np.uint8),iterations=2)
        contours,_=cv2.findContours(edges,cv2.RETR_LIST,cv2.CHAIN_APPROX_SIMPLE)
        for c in sorted(contours,key=cv2.contourArea,reverse=True)[:20]:
            area=cv2.contourArea(c)
            if area < w*h*0.20: continue
            peri=cv2.arcLength(c,True)
            approx=cv2.approxPolyDP(c,0.025*peri,True)
            if len(approx)!=4: continue
            p=order_points(approx.reshape(4,2))
            ww=max(np.linalg.norm(p[1]-p[0]),np.linalg.norm(p[2]-p[3]))
            hh=max(np.linalg.norm(p[3]-p[0]),np.linalg.norm(p[2]-p[1]))
            ratio=ww/max(hh,1)
            if not (1.15 <= ratio <= 1.65): continue
            score=area
            if best is None or score>best[0]: best=(score,rot,p)
    if best is None:
        # Fallback: user can retake/crop; use whole image and rotate to landscape.
        rot=img
        if rot.shape[0]>rot.shape[1]: rot=cv2.rotate(rot,cv2.ROTATE_90_CLOCKWISE)
        return cv2.resize(rot,(1400,1000)),False
    _,rot,p=best
    target=np.array([[0,0],[1399,0],[1399,999],[0,999]],dtype="float32")
    M=cv2.getPerspectiveTransform(p,target)
    warped=cv2.warpPerspective(rot,M,(1400,1000))
    return warped,True

# Template coordinates measured approximately from the supplied LJK photo after perspective correction.
# Five groups: 1-10, 11-20, ... 41-50. Four bubbles A-D.
def read_answers(warped,total=50):
    gray=cv2.cvtColor(warped,cv2.COLOR_BGR2GRAY)
    # Adaptive threshold handles mild lighting variation.
    th=cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,31,9)
    answers=[]; confidence=[]
    letters="ABCD"
    for q in range(1,total+1):
        group=(q-1)//10
        row=(q-1)%10
        # Coordinates normalized to 1400x1000; approximate positions of bubble centers on supplied form.
        x0=152 + group*244
        y0=445 + row*49.0
        vals=[]
        for j in range(4):
            x=int(x0+j*38)
            y=int(y0)
            # Count dark pixels in central disk, excluding printed ring as much as possible.
            mask=np.zeros(th.shape,dtype=np.uint8)
            cv2.circle(mask,(x,y),6,255,-1)
            vals.append(cv2.countNonZero(cv2.bitwise_and(th,th,mask=mask)))
        order=np.argsort(vals)[::-1]
        top=int(vals[order[0]]); second=int(vals[order[1]])
        # Tunable conservative thresholds; ring-only marks should remain blank.
        if top < 18:
            answers.append(""); confidence.append("kosong")
        elif top-second < 7 or top < 1.18*max(second,1):
            answers.append("?"); confidence.append("periksa")
        else:
            answers.append(letters[int(order[0])]); confidence.append("terbaca")
    return answers,confidence

def decode_upload(data):
    arr=np.frombuffer(data,np.uint8)
    img=cv2.imdecode(arr,cv2.IMREAD_COLOR)
    if img is None: raise ValueError("File gambar tidak dapat dibaca")
    warped,detected=find_page(img)
    return warped,detected

@app.post("/api/scan/{exam_id}")
async def scan(exam_id:str, files:list[UploadFile]=File(...)):
    with conn() as c:
        e=c.execute("SELECT * FROM exams WHERE id=?",(exam_id,)).fetchone()
        if not e: raise HTTPException(404,"Ujian tidak ditemukan")
        total=int(e["total"])
        key={int(r["q"]):r["answer"] for r in c.execute("SELECT q,answer FROM answer_keys WHERE exam_id=?",(exam_id,))}
    if len(key)!=total: raise HTTPException(400,"Kunci jawaban belum lengkap. Lengkapi semua nomor terlebih dahulu.")
    output=[]
    for f in files:
        raw=await f.read()
        try:
            warped,detected=decode_upload(raw)
            answers,conf=read_answers(warped,total)
            correct=sum(1 for i,a in enumerate(answers,1) if a==key.get(i) and a not in ["","?"])
            blank=sum(1 for a in answers if a=="")
            review=sum(1 for a in answers if a=="?")
            wrong=total-correct-blank-review
            score=round(correct/total*100,2)
            rid=str(uuid.uuid4())[:10]
            safe=f.filename.replace("/","_").replace("\\","_")
            savepath=UPLOADS/(rid+"_"+safe)
            savepath.write_bytes(raw)
            status="Perlu diperiksa" if review or not detected else "Selesai"
            with conn() as c:
                c.execute("INSERT INTO results VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(rid,exam_id,"","",str(savepath.relative_to(APP_DIR)),json.dumps(answers),correct,wrong,blank,score,status,datetime.now().isoformat(timespec="seconds")))
            output.append({"id":rid,"filename":f.filename,"answers":answers,"correct":correct,"wrong":wrong,"blank":blank,"review":review,"score":score,"status":status,"page_detected":detected,"note":"Nomor peserta dan nama belum diekstrak otomatis; isi pada hasil koreksi."})
        except Exception as ex:
            output.append({"filename":f.filename,"error":str(ex)})
    return {"results":output}

@app.get("/api/results/{exam_id}")
def results(exam_id:str):
    with conn() as c:
        rows=c.execute("SELECT * FROM results WHERE exam_id=? ORDER BY created DESC",(exam_id,)).fetchall()
    return [dict(r) for r in rows]

@app.post("/api/results/{rid}/identity")
def identity(rid:str,data:dict):
    with conn() as c:
        cur=c.execute("UPDATE results SET student_no=?,student_name=? WHERE id=?",(data.get("student_no",""),data.get("student_name",""),rid))
        if cur.rowcount==0: raise HTTPException(404,"Hasil tidak ditemukan")
    return {"saved":True}

@app.get("/api/export/{exam_id}")
def export(exam_id:str):
    with conn() as c:
        e=c.execute("SELECT * FROM exams WHERE id=?",(exam_id,)).fetchone()
        rows=c.execute("SELECT * FROM results WHERE exam_id=? ORDER BY score DESC",(exam_id,)).fetchall()
    if not e: raise HTTPException(404,"Ujian tidak ditemukan")
    wb=Workbook(); ws=wb.active; ws.title="Rekap Nilai"
    ws.append(["No","Nomor Peserta","Nama Peserta","Benar","Salah","Kosong","Nilai","Status"])
    for i,r in enumerate(rows,1):
        ws.append([i,r["student_no"],r["student_name"],r["correct"],r["wrong"],r["blank"],r["score"],r["status"]])
    ws.column_dimensions["C"].width=28
    path=DATA/f"rekap_{exam_id}.xlsx"; wb.save(path)
    return FileResponse(path,filename=f"Rekap_{e['name']}.xlsx")

@app.get("/api/analytics/{exam_id}")
def analytics(exam_id:str):
    with conn() as c:
        key={int(r["q"]):r["answer"] for r in c.execute("SELECT q,answer FROM answer_keys WHERE exam_id=?",(exam_id,))}
        rows=c.execute("SELECT answers FROM results WHERE exam_id=?",(exam_id,)).fetchall()
    counts=[]
    for q in sorted(key):
        n=sum(1 for r in rows if json.loads(r["answers"])[q-1]==key[q])
        counts.append({"question":q,"correct":n,"total":len(rows),"percent":round(n/len(rows)*100,1) if rows else 0})
    return {"students":len(rows),"questions":counts}
