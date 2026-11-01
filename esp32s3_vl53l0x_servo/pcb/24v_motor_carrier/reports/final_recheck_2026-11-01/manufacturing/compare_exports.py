"""Compare each frozen ZIP manufacturing file with newly generated native data."""
from pathlib import Path
import hashlib
import json
import re
import sys
import zipfile
import difflib

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[2]
OLD=PROJECT/'fabrication/prototype_r3_2026-10-31_final/ESP32S3_CARRIER_PROTOTYPE_FAB.zip'
FRESH=HERE/'normal/gerber_drill'
sys.path.insert(0,'/tmp/kicad_pdf_tools')
import pymupdf

def sha(value):return hashlib.sha256(value).hexdigest()
def normalized_text(data,extension):
    lines=data.decode().splitlines(); kept=[]; ignored=[]
    for line in lines:
        dynamic=(line.startswith('%TF.CreationDate,') or re.match(r'^G04 Created by KiCad .* date ',line)) if extension!='.drl' else (line.startswith('; #@! TF.CreationDate,') or re.match(r'^; DRILL file KiCad .* date ',line))
        if dynamic:ignored.append(line)
        else:kept.append(line)
    return '\n'.join(kept)+'\n',ignored

def pdf_info(data):
    doc=pymupdf.open(stream=data,filetype='pdf');pages=[]
    for page in doc:
        image=page.get_pixmap(matrix=pymupdf.Matrix(200/72,200/72),alpha=False)
        pages.append({'page_points':list(page.rect),'pixel_sha256_200dpi':sha(image.samples),
                      'text':page.get_text(),'vector_drawings':page.get_drawings()})
    return pages

def compare_set(archive,fresh,label):
    report={'label':label,'files':[],'all_gerber_drill_geometry_equal':True,'all_pdf_renderings_equal':True,'unexpected_members':[]}
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        for name in z.namelist():
            suffix=Path(name).suffix
            p=fresh/name
            if name=='MANUFACTURING_NOTE.txt':p=HERE/'normal/MANUFACTURING_NOTE.txt'
            if not p.exists():report['unexpected_members'].append(name);continue
            a=z.read(name);b=p.read_bytes();r={'file':name,'frozen_sha256':sha(a),'fresh_sha256':sha(b),'binary_identical':a==b}
            if suffix in {'.gtl','.gbl','.gts','.gbs','.gto','.gbo','.gm1','.drl'}:
                aa,ia=normalized_text(a,suffix);bb,ib=normalized_text(b,suffix)
                r.update({'geometry_text_equal_after_explicit_date_metadata_exclusion':aa==bb,'normalized_sha256_frozen':sha(aa.encode()),'normalized_sha256_fresh':sha(bb.encode()),'excluded_frozen_lines':ia,'excluded_fresh_lines':ib})
                if aa!=bb:
                    r['normalized_diff']=list(difflib.unified_diff(aa.splitlines(),bb.splitlines(),fromfile='frozen',tofile='fresh'))
                    report['all_gerber_drill_geometry_equal']=False
            elif suffix=='.gbrjob':
                aa=json.loads(a);bb=json.loads(b)
                r['excluded_frozen_creation_date']=aa.get('Header',{}).pop('CreationDate',None)
                r['excluded_fresh_creation_date']=bb.get('Header',{}).pop('CreationDate',None)
                r['job_equal_except_creation_date']=aa==bb
                if aa!=bb:report['all_gerber_drill_geometry_equal']=False
            elif suffix=='.pdf':
                aa=pdf_info(a);bb=pdf_info(b)
                r['pages_equal_at_200dpi']=[v['pixel_sha256_200dpi'] for v in aa]==[v['pixel_sha256_200dpi'] for v in bb]
                r['page_text_equal']=[v['text'] for v in aa]==[v['text'] for v in bb]
                r['page_bounds_equal']=[v['page_points'] for v in aa]==[v['page_points'] for v in bb]
                r['frozen_page_raster_hashes']=[v['pixel_sha256_200dpi'] for v in aa]
                r['fresh_page_raster_hashes']=[v['pixel_sha256_200dpi'] for v in bb]
                if not r['pages_equal_at_200dpi']:report['all_pdf_renderings_equal']=False
            else:r['text_equal']=a.decode(errors='replace')==b.decode(errors='replace')
            report['files'].append(r)
        report['zip_members']=z.namelist();report['zip_crc_passed']=True
        report['missing_frozen_manufacturing_files_in_fresh']=[n for n in z.namelist() if n!='MANUFACTURING_NOTE.txt' and not (fresh/n).exists()]
    report['extra_manufacturing_files_not_in_frozen']=[p.name for p in fresh.iterdir() if p.is_file() and p.name not in report['zip_members']]
    return report

def main():
    report={'frozen_zip':str(OLD),'frozen_zip_sha256':sha(OLD.read_bytes()),
            'metadata_exclusions':'Only explicit Gerber/Excellon creation-date records and Gerber job Header.CreationDate. No aperture, polarity, net, coordinate, tool, profile, unit, mask, or layer records excluded. PDF comparison renders full pages at 200dpi; binary PDF metadata is not used as geometry evidence.'}
    report['working_pro_exports_vs_frozen_zip']=compare_set(OLD,FRESH,'current working PRO exports')
    report['frozen_pro_exports_vs_frozen_zip']=compare_set(OLD,HERE/'frozen_pro_current_board/gerber_drill','old frozen PRO with current R3 PCB')
    (HERE/'export_comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:{'geometry_equal':v['all_gerber_drill_geometry_equal'],'pdfs_equal':v['all_pdf_renderings_equal'],'missing':v['missing_frozen_manufacturing_files_in_fresh'],'extra':v['extra_manufacturing_files_not_in_frozen']} for k,v in report.items() if isinstance(v,dict)},indent=2))

if __name__=='__main__':main()
