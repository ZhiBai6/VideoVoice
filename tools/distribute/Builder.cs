using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Threading;

namespace VideoVoice.Distribution {
    sealed class Builder {
        internal Action<int,string> Progress = delegate {};
        internal volatile bool Stop;
        readonly byte[] buffer = new byte[512*1024];
        internal string Folder;

        string Hash(Entry entry, Stream destination) {
            using(var sha=new SHA256CryptoServiceProvider())
            using(var input=entry.Open()) {
                long count=0;
                for(;;) {
                    if(Stop) throw new OperationCanceledException();
                    int n=input.Read(buffer,0,buffer.Length);
                    if(n==0) break;
                    count+=n;
                    if(count>entry.Size) throw new IOException("源文件已变化，请重试。");
                    sha.TransformBlock(buffer,0,n,buffer,0);
                    if(destination!=null) destination.Write(buffer,0,n);
                }
                if(count!=entry.Size) throw new IOException("源文件不完整，请检查。");
                sha.TransformFinalBlock(new byte[0],0,0);
                return BitConverter.ToString(sha.Hash).Replace("-","").ToLowerInvariant();
            }
        }

        void Inspect(Catalog catalog,string label,int start,int span) {
            int i=0;
            foreach(Entry e in catalog.Files.Values) {
                if(Stop) throw new OperationCanceledException();
                if(i%12==0) Progress(start+span*i/catalog.Files.Count,label+"   "+i+" / "+catalog.Files.Count);
                if(e.Hash==null) e.Hash=Hash(e,null);
                i++;
            }
        }

        internal string Run(string from,string previous,string output) {
            if(!Directory.Exists(output)) throw new DirectoryNotFoundException("请选择有效的保存位置。");
            using(var now=Catalog.Load(from,true))
            using(var before=String.IsNullOrEmpty(previous)?null:Catalog.Load(previous,false)) {
                Inspect(now,"核对新版文件",0,40);
                if(before!=null) Inspect(before,"核对接收设备版本",40,30);
                var changed=now.Files.Values.Where(f=>before!=null &&
                    (!before.Files.ContainsKey(f.Name) || before.Files[f.Name].Hash!=f.Hash)).ToList();
                int obsolete=before==null?0:before.Files.Keys.Except(now.Files.Keys,StringComparer.OrdinalIgnoreCase).Count();
                if(Stop) throw new OperationCanceledException();
                string stamp=DateTime.Now.ToString("yyyyMMdd-HHmmss-fff");
                Folder=Path.Combine(output,"VideoVoice-"+stamp);
                if(Directory.Exists(Folder)) throw new IOException("请稍后重试。");
                Directory.CreateDirectory(Folder);
                string message="清单已生成，可用于下次对比。";
                if(changed.Count>0) {
                    string name=Path.Combine(Folder,"VideoVoice-Update.zip");
                    string part=name+".part";
                    try {
                        using(var file=new FileStream(part,FileMode.CreateNew,FileAccess.Write))
                        using(var zip=new ZipArchive(file,ZipArchiveMode.Create)) {
                            int i=0;
                            foreach(Entry e in changed) {
                                Progress(70+i*29/changed.Count,"打包变动文件   "+(++i)+" / "+changed.Count);
                                var member=zip.CreateEntry(e.Name,CompressionLevel.Fastest);
                                using(var sink=member.Open()) {
                                    if(Hash(e,sink)!=e.Hash) throw new IOException("源文件发生变化，请重试。");
                                }
                            }
                        }
                        File.Move(part,name);
                    } finally {
                        if(File.Exists(part)) File.Delete(part);
                    }
                    message=String.Format("已打包 {0} 个文件，共 {1:F2} MB。",changed.Count,new FileInfo(name).Length/1000000.0);
                } else if(before!=null) message="程序文件一致，无需发送更新包。";
                now.Save(Path.Combine(Folder,"VideoVoice.vvlist"));
                if(obsolete>0) message+=" 旧版有额外文件，本工具不会删除。";
                Progress(100,message);
                return message;
            }
        }
    }
}
