"""Optional academic experiment. CSV: contract_id,text,label (one label per row).
Run from repository root after installing requirements-ai.txt.
Requires sufficiently many independently labeled contracts per class.
"""
import argparse, csv, json
from pathlib import Path
import numpy as np
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import accuracy_score, classification_report
from transformers import AutoTokenizer, AutoModelForSequenceClassification, Trainer, TrainingArguments
import torch
p=argparse.ArgumentParser();p.add_argument('csv');p.add_argument('--output',default='ml/saved_models/legalbert');p.add_argument('--epochs',type=int,default=3);a=p.parse_args()
rows=list(csv.DictReader(open(a.csv,encoding='utf-8-sig')))
labels=sorted(set(r['label'] for r in rows)); ids={x:i for i,x in enumerate(labels)}
if len(labels)<2: raise ValueError('Provide at least two classes.')
groups=[r['contract_id'] for r in rows]; split=GroupShuffleSplit(n_splits=1,test_size=.2,random_state=42); tr,te=next(split.split(rows,groups=groups)); split2=GroupShuffleSplit(n_splits=1,test_size=.2,random_state=43); x,y=next(split2.split(tr,groups=[groups[i] for i in tr])); tr,va=tr[x],tr[y]
for name,indices in [('training',tr),('validation',va),('test',te)]:
 if set(rows[i]['label'] for i in indices)!=set(labels):raise ValueError(f'{name} split lacks classes; add more independently labeled contracts per class.')
base='nlpaueb/legal-bert-base-uncased'; tok=AutoTokenizer.from_pretrained(base)
class DS(torch.utils.data.Dataset):
 def __init__(self,idx):self.idx=idx
 def __len__(self):return len(self.idx)
 def __getitem__(self,j):
  r=rows[self.idx[j]]; d=tok(r['text'],truncation=True,padding='max_length',max_length=256,return_tensors='pt');return {**{k:v[0] for k,v in d.items()},'labels':torch.tensor(ids[r['label']])}
model=AutoModelForSequenceClassification.from_pretrained(base,num_labels=len(labels),id2label=dict(enumerate(labels)),label2id=ids)
args=TrainingArguments(output_dir=a.output+'/checkpoints',num_train_epochs=a.epochs,per_device_train_batch_size=8,per_device_eval_batch_size=8,report_to='none',seed=42)
trainer=Trainer(model=model,args=args,train_dataset=DS(tr),eval_dataset=DS(va));trainer.train();pred=trainer.predict(DS(te)); report=classification_report(pred.label_ids,np.argmax(pred.predictions,axis=1),labels=list(range(len(labels))),target_names=labels,zero_division=0,output_dict=True);print(json.dumps(report,indent=2));trainer.save_model(a.output);tok.save_pretrained(a.output);Path(a.output,'test_metrics.json').write_text(json.dumps(report,indent=2))

