"""Evaluate local vision model using rendered invoice pages, never OCR or XML input."""
import argparse,base64,hashlib,json,logging,tempfile,time
from pathlib import Path
from urllib.request import Request,urlopen
import review_flow
import workflow
from vision_backend import ollama_extract,run,evaluate

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",default="qwen3.5:9b-q8_0")
    p.add_argument("--endpoint",default="http://127.0.0.1:11434")
    p.add_argument("--file",default="UC1_F202500003_00-INV_20250701_EN16931_FX.pdf")
    p.add_argument("--dpi",type=int,choices=[150,200,300],default=200)
    p.add_argument("--output",type=Path,default=Path("vision-results-qwen9b"))
    p.add_argument("--separate-description",action="store_true",
                   help="Experiment: extract item and description separately")
    p.add_argument("--compare-decimal-comma",action="store_true",
                   help="Also score with explicit decimal-comma normalization")
    p.add_argument("--explicit-net-line-total",action="store_true",
                   help="Experiment: distinguish printed HT from TTC line amounts")
    a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(),logging.FileHandler(a.output/"run.log",encoding="utf-8")])
    report={"complete":False,"model":a.model,"dpi":a.dpi,"input":"rendered page images only",
            "think":False,"num_ctx":8192,"num_predict":2048,
            "separate_description":a.separate_description,
            "explicit_net_line_total":a.explicit_net_line_total,
            "compare_decimal_comma":a.compare_decimal_comma,"results":[]}
    def save():
        tmp=a.output/"report.tmp"
        tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2))
        tmp.replace(a.output/"report.json")
    save()
    start=time.monotonic()
    row={"file":a.file}
    try:
        request=Request(a.endpoint.rstrip("/")+"/api/show",
            data=json.dumps({"model":a.model}).encode(),headers={"Content-Type":"application/json"})
        with urlopen(request,timeout=30) as response:
            info=json.load(response)
        logging.info("MODEL capabilities=%s",info.get("capabilities"))
        if "vision" not in info.get("capabilities",[]):
            raise ValueError("Model does not advertise vision capability. No generation request sent.")
        pdf=workflow.DATA/a.file
        if pdf.parent.resolve()!=workflow.DATA.resolve() or pdf.suffix.lower()!=".pdf":
            raise ValueError("Expected PDF basename")
        row["sha256"]=hashlib.sha256(pdf.read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            run(["pdftoppm","-r",str(a.dpi),"-png",str(pdf.resolve()),str(Path(directory)/"page")])
            pages=sorted(Path(directory).glob("page-*.png"),key=lambda f:int(f.stem.split("-")[-1]))
            if not pages:
                raise ValueError("No rendered pages")
            images=[base64.b64encode(f.read_bytes()).decode() for f in pages]
            logging.info("VISION INPUT pages=%d PNG_bytes=%d",len(pages),sum(f.stat().st_size for f in pages))
            result=ollama_extract("",a.model,a.endpoint,think=False,images=images,
                    raw_path=a.output/(pdf.stem+".stream.jsonl"),
                    separate_description=a.separate_description,
                    explicit_net_line_total=a.explicit_net_line_total)
        (a.output/(pdf.stem+".json")).write_text(json.dumps(result,ensure_ascii=False,indent=2))
        # Reference XML is read only after inference, never included in the request.
        reference=workflow.reference_invoice(pdf)
        row["differences"]=evaluate(reference,result)
        row["status"]="pass" if not row["differences"] else "mismatch"
        if a.compare_decimal_comma:
            normalized, _ = review_flow.normalize(result, comma=True)
            row["decimal_normalized_differences"] = evaluate(reference,normalized)
        if a.separate_description:
            row["descriptions_present"] = sum(bool(line["description"]) for line in result["lines"])
    except KeyboardInterrupt:
        row["status"]="interrupted"
    except Exception as exc:
        logging.exception("VISION ERROR")
        row.update(status="error",error=f"{type(exc).__name__}: {exc}")
    row["elapsed_seconds"]=round(time.monotonic()-start,2)
    report["results"]=[row]
    report["complete"]=row["status"]!="interrupted"
    save()
    print(json.dumps(row,ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
