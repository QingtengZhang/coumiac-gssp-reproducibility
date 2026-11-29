// Binary stream of finest available OSGB triangle meshes; read-only source.
const fs=require('fs'),path=require('path'),{once}=require('events');
const {parse}=require('./scan_models.cjs');
const dependency=process.env.FF_OSG_DEPENDENCY || path.join(__dirname,'.dependencies/osg-serializer-js');
const Input=require(path.join(dependency,'Source/Input/InputStream'));
const stride=[1,1,2,2,4,4,4,8,2,3,4,4,4,6,8,8,12,16,16,24,32,2,3,4,6,8,8,12,16,8,12,16,8,8];
Input.prototype.readArray=function(){
 const io=this.inputOperator,id=io.readUInt();if(this._arrayMap[id])return this._arrayMap[id];
 const type=io.readInt(),n=io.readInt();if(n<0||!stride[type])throw Error('Invalid array');
 this.readBeginBracket();const start=io._position;io._position+=n*stride[type];this.readEndBracket();
 return this._arrayMap[id]={length:n,arrayType:type,raw:io._buffer.subarray(start,start+n*stride[type])};
};
Input.prototype.readPrimitiveSet=function(){
 const io=this.inputOperator,type=io.readInt(),value=io.readInt(),numInstances=io.version>96?io.readUInt():0;
 if(![52,53,54].includes(type)||value!==4||numInstances>1)throw Error('Unexpected primitive');
 const count=io.readUInt(),width=({52:1,53:2,54:4})[type];
 this.readBeginBracket();const start=io._position;io._position+=count*width;this.readEndBracket();
 return {value,count,numInstances,width,raw:io._buffer.subarray(start,start+count*width)};
};
let tree;const readObj=Input.prototype.readObject;
Input.prototype.readObject=function(...a){const n=readObj.apply(this,a);tree=n;return n};
function leaves(root){let out=[],seen=new Set();function walk(n,refined=false){
 if(!n||seen.has(n))return;seen.add(n);const ext=(n.FileNames||[]).some(s=>s.toLowerCase().endsWith('.osgb'));
 if(n.Type==='osg::Geometry'){if(!refined)out.push(n);return}
 for(const c of n.Children||[])walk(c,refined||ext);
 }walk(root);return out}
async function write(b){if(!process.stdout.write(b))await once(process.stdout,'drain')}
async function main(){
 const group=process.argv[2],root=path.resolve(process.argv[3]),prior=path.resolve(process.argv[4]),boundsOnly=process.argv.includes('--bounds');
 if(!['site','local'].includes(group))throw Error('Unknown model group');
 const files=fs.readFileSync(prior+'/'+group+'_files.jsonl','utf8').trim().split('\n').map(JSON.parse).filter(s=>s.leafGeometryCount>0);
 let total={files:0,meshes:0,vertices:0,triangles:0};
 const bounds=[Infinity,Infinity,Infinity,-Infinity,-Infinity,-Infinity];
 for(const record of files){
  const buf=fs.readFileSync(path.join(root,record.file));parse(buf);
  for(const g of leaves(tree)){
   if(g.VertexArray.arrayType!==16)throw Error('Expected float32 xyz');
   for(const prim of g.PrimitiveSetList){
    if(prim.count%3)throw Error('Invalid triangle indices');
    if(boundsOnly){
     const raw=g.VertexArray.raw;
     for(let j=0;j<g.VertexArray.length;j++)for(let k=0;k<3;k++){
      const v=raw.readFloatLE(j*12+k*4);if(v<bounds[k])bounds[k]=v;if(v>bounds[k+3])bounds[k+3]=v;
     }
    }else{
     let h=Buffer.alloc(12);h.writeUInt32LE(g.VertexArray.length,0);h.writeUInt32LE(prim.count/3,4);h.writeUInt32LE(prim.width,8);
     await write(h);await write(g.VertexArray.raw);await write(prim.raw);
    }
    total.meshes++;total.vertices+=g.VertexArray.length;total.triangles+=prim.count/3;
   }
  }
  total.files++;
 }
 const expected=JSON.parse(fs.readFileSync(prior+'/'+group+'_summary.json','utf8')).finest;
 if(total.vertices!==expected.vertices||total.triangles!==expected.triangles)throw Error('Geometry counts differ from audit');
 if(boundsOnly)console.log(JSON.stringify({group,bounds_xyz:bounds,counts:total}));
}
main().catch(e=>{console.error(e.stack||e);process.exitCode=1});
