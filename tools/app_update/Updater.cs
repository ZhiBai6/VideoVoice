using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

namespace VideoVoice.Releases {
    static class Updater {
        static readonly string Here=Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
        static string Root,Job;
        static string PathAt(string path) {return Contract.Join(Root,path);}
        static string InJob(string path) {return Contract.Join(Job,path);}
        static string Area(string id) {
            Contract.Require(Regex.IsMatch(id,@"\A[0-9a-f]{32}\z"),"任务编号无效。");
            return PathAt("data/software-updates/"+id);
        }
        static string VersionAtRoot() {
            string s=File.ReadAllText(PathAt(Contract.VersionFile)).Trim();
            Contract.Require(Contract.VersionPattern.IsMatch(s),"本机版本无效。");
            return s;
        }
        static Release ReadRelease() {
            var r=Contract.Read(InJob(Contract.Filename));
            Contract.Require(new Version(r.version)>new Version(VersionAtRoot()),"不允许降级或重复安装。");
            return r;
        }
        static bool Extract(Release r,bool patch) {
            Package file=patch?r.patch:r.full;
            Contract.Require(file!=null && (!patch || file.from==VersionAtRoot()),"增量包不适用。");
            string package=PathAt("data/software-updates/"+file.sha256+".part");
            Contract.Require(new FileInfo(package).Length==file.size && Contract.HashFile(package)==file.sha256,
                             "更新包校验未通过。");
            var targets=r.files.ToDictionary(i=>i.path,StringComparer.Ordinal);
            var seen=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            using(var archive=ZipFile.OpenRead(package)) {
                foreach(var member in archive.Entries) {
                    string name=member.FullName;
                    if(name.StartsWith("VideoVoice/",StringComparison.Ordinal)) name=name.Substring(11);
                    if(name=="models/qwen3-tts-0.6b/LICENSE" && !patch) continue;
                    Contract.Require(seen.Add(name) && targets.ContainsKey(name),"更新包中出现未签名或重复的文件。");
                    var item=targets[name];
                    Contract.Require(item.size==member.Length,"文件长度不符。");
                    string target=InJob("new/"+name);
                    Directory.CreateDirectory(Path.GetDirectoryName(target));
                    using(var src=member.Open())
                    using(var output=new FileStream(target,FileMode.CreateNew,FileAccess.Write)) {
                        byte[] buf=new byte[131072]; long count=0;
                        for(int n;(n=src.Read(buf,0,buf.Length))>0;) {
                            count+=n;
                            Contract.Require(count<=item.size,"解压长度不符。");
                            output.Write(buf,0,n);
                        }
                    }
                    Contract.Require(Contract.Match(target,item),"文件损坏。");
                }
            }
            if(!patch) Contract.Require(seen.Count==targets.Count,"完整包缺少文件。");
            foreach(var item in r.files)
                if(!seen.Contains(item.path) && !Contract.Match(PathAt(item.path),item)) return false;
            string version=File.ReadAllText(InJob("new/"+Contract.VersionFile)).Trim();
            Contract.Require(version==r.version && seen.Contains("VideoVoice.exe"),"主程序版本不一致。");
            File.Copy(Assembly.GetExecutingAssembly().Location,InJob("Apply.exe"),false);
            return true;
        }
        static Process Start(string args) {
            var info=new ProcessStartInfo(PathAt("VideoVoice.exe"),args) {
                WorkingDirectory=Root,UseShellExecute=false,CreateNoWindow=args.Length!=0,
                WindowStyle=args.Length==0?ProcessWindowStyle.Normal:ProcessWindowStyle.Hidden
            };
            info.EnvironmentVariables["PYINSTALLER_RESET_ENVIRONMENT"]="1";
            return Process.Start(info);
        }
        static void Record(string msg) {
            string file=PathAt("data/software-updates/result.txt");
            try {
                if(!File.Exists(file)) File.WriteAllText(file,msg,Contract.Utf8);
            } catch(IOException){}
        }
        static int Apply(int pid) {
            var current=new DirectoryInfo(Here);
            Root=current.Parent.Parent.Parent.FullName;
            Job=Area(current.Name);
            Contract.Require(String.Equals(Job,Here,StringComparison.OrdinalIgnoreCase),"升级程序位置无效。");
            Contract.Require(Contract.HashFile(PathAt(Contract.Helper))==Contract.HashFile(InJob("Apply.exe")),"升级工具已改变。");
            var r=ReadRelease();
            try {
                using(var parent=Process.GetProcessById(pid))
                    Contract.Require(parent.WaitForExit(120000),"软件没有正常退出，本次升级已取消。");
            } catch(ArgumentException) {}
            // Qt releases app.lock on normal exit. Keep other launches out during the swap.
            using(var guard=new FileStream(PathAt("data/app.lock"),FileMode.CreateNew,
                                          FileAccess.Write,FileShare.None,4096,FileOptions.DeleteOnClose)) {
                ReplaceAndCheck(r);
            }
            Start("");
            return 0;
        }
        static void ReplaceAndCheck(Release r) {
            var list=new List<FileItem>();
            var moved=new List<FileItem>();
            var added=new HashSet<string>();
            string result;
            try {
                foreach(var item in r.files) {
                    string target=PathAt(item.path);
                    string staged=InJob("new/"+item.path);
                    if(File.Exists(staged)) {
                        Contract.Require(Contract.Match(staged,item),"已下载文件变动，拒绝升级。");
                        if(!Contract.Match(target,item))list.Add(item);
                    } else Contract.Require(Contract.Match(target,item),"本机文件已经变动，请重新下载。");
                }
                // The main executable is replaced last. Only previously verified program files are touched.
                foreach(var item in list.OrderBy(i=>i.path=="VideoVoice.exe"?1:0)) {
                    string target=PathAt(item.path), staged=InJob("new/"+item.path),backup=InJob("backup/"+item.path);
                    Directory.CreateDirectory(Path.GetDirectoryName(target));
                    Directory.CreateDirectory(Path.GetDirectoryName(backup));
                    if(File.Exists(target)) File.Replace(staged,target,backup,true);
                    else {File.Move(staged,target);added.Add(item.path);}
                    moved.Add(item);
                    Contract.Require(Contract.Match(target,item),"写入后校验失败。");
                }
                using(var check=Start("--check-upgrade "+r.version)) {
                    if(!check.WaitForExit(60000)) {
                        check.Kill();check.WaitForExit();
                        throw new IOException("新版启动检测超时。");
                    }
                    Contract.Require(check.ExitCode==0,"新版启动自检未通过。");
                }
                result="软件已更新至 "+r.version+"。";
            } catch(Exception e) {
                bool restored=true;
                moved.Reverse();
                foreach(var item in moved) {
                    try {
                        string target=PathAt(item.path);
                        if(added.Contains(item.path)) File.Delete(target);
                        else File.Replace(InJob("backup/"+item.path),target,null,true);
                    } catch {restored=false;}
                }
                if(!restored)throw new IOException("未能完全恢复旧版。请保留备份目录并重新解压完整包。\n"+Job,e);
                result="更新未完成，已保留原版。"+e.Message;
            }
            Record(result);
            try { File.WriteAllText(InJob("finished"),"done"); } catch(IOException){}
        }
        [STAThread]
        static int Main(string[] args) {
            bool apply=args.Length==2 && args[0]=="--apply";
            try {
                if(args.Length==1 && args[0]=="--verify") {
                    using(var input=Console.OpenStandardInput())
                    using(var buffer=new MemoryStream()) {
                        byte[] block=new byte[65536];
                        for(int n;(n=input.Read(block,0,block.Length))>0;) {
                            Contract.Require(buffer.Length+n<=Contract.Limit,"清单过大。");
                            buffer.Write(block,0,n);
                        }
                        var bytes=Contract.Utf8.GetBytes(Contract.Json.Serialize(Contract.Verify(buffer.ToArray())));
                        using(var output=Console.OpenStandardOutput()) output.Write(bytes,0,bytes.Length);
                        return 0;
                    }
                }
                if(args.Length==3 && args[0]=="--stage") {
                    Root=Directory.GetParent(Here).FullName;
                    Job=Area(args[1]);
                    return Extract(ReadRelease(),args[2]=="patch")?0:12;
                }
                if(apply)return Apply(Int32.Parse(args[1]));
                return 2;
            } catch(Exception e) {
                if(apply) MessageBox.Show(e.Message,"VideoVoice 更新未完成",MessageBoxButtons.OK,MessageBoxIcon.Warning);
                else {
                    try {var b=Contract.Utf8.GetBytes(e.Message);using(var s=Console.OpenStandardError())s.Write(b,0,b.Length);}
                    catch{}
                }
                return 1;
            }
        }
    }
}
