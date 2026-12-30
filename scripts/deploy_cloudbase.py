"""Upload an allowlisted source package and deploy the isolated friend-test service.
Never prints server secrets or signed upload URLs. Uses an already authorized CLI.
"""
import argparse,json,os,subprocess,tempfile,zipfile,io
from pathlib import Path
from urllib.request import Request,urlopen
CLI=os.environ.get('MOVECLUB_TCB_CLI','tcb')
ENV=os.environ.get('FIT_CLOUDBASE_ENV','')
SERVICE='fitness-friends-test'
ROOT=Path(__file__).resolve().parents[1]
def call(service,action,body,version=None):
 if not ENV:raise RuntimeError('请先设置 FIT_CLOUDBASE_ENV 为自己的环境 ID')
 args=[CLI,'api',service,action,'--body',json.dumps(body,separators=(',',':')),'--json']
 if version:args+=['--api-version',version]
 result=subprocess.run(args,capture_output=True,text=True)
 try:value=json.loads(result.stdout[result.stdout.index('{'):])
 except Exception:raise RuntimeError('Cloud API returned an unrecognized response; raw output withheld') from None
 if result.returncode or 'error' in value:
  error=value.get('error',{});raise RuntimeError('Cloud API failed: '+str(error.get('code','unknown'))+' '+str(error.get('message',''))[:250])
 return value.get('data',value)
def package():
 paths=[ROOT/'Dockerfile']+[ROOT/'server'/n for n in ['wsgi.py','cloud_app.py','cloud_circles.py','cloud_social.py','cloud_experience.py','cloud_workouts.py','meals.py','meal_vision.py','meal_deepseek.py','meal_foods.json','auth.py','wechat_login.py','requirements.txt']]
 paths+=sorted((ROOT/'web').rglob('*'))
 buffer=io.BytesIO()
 with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as out:
  for path in paths:
   if path.is_file():out.write(path,path.relative_to(ROOT))
 return buffer.getvalue()
def deploy(config,update=False,service=SERVICE):
 expected={SERVICE:'fitness_','moveclub-live':'moveclub_live_'}
 if service not in expected or config.get('FIT_TABLE_PREFIX','fitness_')!=expected[service]:raise RuntimeError('Service and business namespace do not match')
 state=call('tcbr','DescribeEnvBaseInfo',{'EnvId':ENV},'2022-02-17')
 if not state.get('IsExist') or state.get('EnvBaseInfo',{}).get('Status')!='normal':raise RuntimeError('Cloud Run environment is not ready; no resources created')
 existing=call('tcbr','DescribeCloudRunServers',{'EnvId':ENV,'ServerName':service,'PageSize':10,'PageNum':1},'2022-02-17')
 # Initial deployment only. Updating a service requires a separate reviewed workflow.
 if not update and (existing.get('ServerList') or existing.get('Servers')):raise RuntimeError('Target service already exists; stopped to prevent unintended update')
 if update:call('tcbr','DescribeCloudRunServerDetail',{'EnvId':ENV,'ServerName':service},'2022-02-17')
 upload=call('tcb','DescribeCloudBaseBuildService',{'EnvId':ENV,'ServiceName':service})
 request=Request(upload['UploadUrl'],data=package(),method='PUT',headers={x['Key']:x['Value'] for x in upload.get('UploadHeaders',[])})
 with urlopen(request,timeout=120) as response:
  if response.status not in (200,201,204):raise RuntimeError('Source upload failed')
 print('Allowlisted source uploaded; local database, user photos, and credential files excluded.',flush=True)
 items=[{'Key':'Port','IntValue':8080},{'Key':'MinNum','IntValue':0},{'Key':'MaxNum','IntValue':1},
  {'Key':'CpuSpecs','FloatValue':0.25},{'Key':'MemSpecs','FloatValue':0.5},
  {'Key':'HasDockerfile','BoolValue':True},{'Key':'Dockerfile','Value':'Dockerfile'},
  {'Key':'EnvParam','Value':json.dumps(config)},{'Key':'AccessTypes','ArrayValue':['PUBLIC']}]
 result=call('tcbr','UpdateCloudRunServer' if update else 'CreateCloudRunServer',{'EnvId':ENV,'ServerName':service,'DeployInfo':{'DeployType':'package','PackageName':upload['PackageName'],'PackageVersion':upload['PackageVersion'],'ReleaseType':'FULL'},'Items':items},'2022-02-17')
 print('Deployment submitted for '+service+'. RequestId: '+str(result.get('RequestId','')),flush=True)
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--runtime-config',type=Path,required=True);parser.add_argument('--update',action='store_true');parser.add_argument('--service',choices=[SERVICE,'moveclub-live'],default=SERVICE);args=parser.parse_args()
 config=json.loads(args.runtime_config.read_text())
 if config.get('FIT_BACKEND')!='cloudbase' or config.get('FIT_CLOUDBASE_ENV')!=ENV:raise SystemExit('Runtime configuration does not match the isolated cloud backend')
 deploy(config,args.update,args.service)
