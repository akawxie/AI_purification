from acquire import *
for id in ['csm5gsmr5t','2w64h8pvkc','7v5p4gsh4z']:
 for suffix in ['snapshot/1','files?folder_id=root&version=1&$start=0&$limit=1000','folders/1']:
  get('vl-'+id+'-'+suffix.split('/')[0].split('?')[0]+'.json','https://data.mendeley.com/public-api/datasets/'+id+'/'+suffix)
