"""Ensure cloud releases include runtime imports and exclude private inputs."""
import ast
import importlib.util
import io
import unittest
import zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('deploy',ROOT/'scripts/deploy_cloudbase.py')
deploy=importlib.util.module_from_spec(spec);spec.loader.exec_module(deploy)

class PackageTests(unittest.TestCase):
 def test_runtime_imports_and_privacy(self):
  archive=zipfile.ZipFile(io.BytesIO(deploy.package()));names=set(archive.namelist())
  self.assertIn('server/wechat_login.py',names)
  for name in names:
   self.assertFalse(any(part.startswith('.') for part in Path(name).parts),name)
   self.assertTrue(name=='Dockerfile' or name.startswith(('server/','web/')),name)
   if name.startswith('server/') and name.endswith('.py'):
    tree=ast.parse(archive.read(name))
    for node in ast.walk(tree):
     if isinstance(node,ast.Import):
      for module in node.names:
       local=ROOT/'server'/(module.name.split('.')[0]+'.py')
       # wsgi's alternate SQLite adapter is intentionally excluded from cloud releases.
       if local.exists() and not (name=='server/wsgi.py' and module.name=='app'):self.assertIn('server/'+local.name,names)

if __name__=='__main__':unittest.main()
