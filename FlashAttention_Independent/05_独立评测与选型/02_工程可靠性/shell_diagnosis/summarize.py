"""Complete the per-case evidence including branches which stopped on timing warnings."""
from pathlib import Path
import sys
A=Path(__file__).resolve().parent
program=(A/'tabulate.py').read_text()
program=program.replace("'slow_core','slow_all'","'slow_core','slow_all','slow_ready','slow_pending'")
exec(compile(program,str(A/'tabulate.py'),'exec'))
