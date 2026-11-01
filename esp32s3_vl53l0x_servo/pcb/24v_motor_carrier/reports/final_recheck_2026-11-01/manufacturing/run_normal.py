from pathlib import Path
import importlib.util,sys
p=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('release_prototype',p/'scripts/release_prototype.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
m.PROJECT=p
sys.argv=[str(p/'scripts/release_prototype.py'),'--cli',str(Path(__file__).resolve().parent/'kicad-cli'),'--output',str(Path(__file__).resolve().parent/'normal')]
sys.exit(m.main())
