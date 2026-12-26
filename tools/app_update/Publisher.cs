using System;
using System.IO;
using System.Linq;
using System.Drawing;
using System.Reflection;
using System.Security.Cryptography;
using System.IO.Compression;
using System.Collections.Generic;
using System.Threading.Tasks;
using System.Windows.Forms;
using VideoVoice.Distribution;

namespace VideoVoice.Releases {
    sealed class Publisher : Form {
        static readonly string Home=Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
        static byte[] SigningKey(bool cloud) {
            if(cloud) {
                string encoded=Environment.GetEnvironmentVariable("VIDEOVOICE_SIGNING_KEY");
                Environment.SetEnvironmentVariable("VIDEOVOICE_SIGNING_KEY",null);
                Contract.Require(!String.IsNullOrWhiteSpace(encoded),"Missing signing key in the release environment.");
                return Convert.FromBase64String(encoded);
            }
            string path=Contract.Join(Home,".publisher/signing.dpapi");
            Contract.Require(File.Exists(path),"找不到发布密钥，请在原发布电脑上运行助手。");
            return ProtectedData.Unprotect(File.ReadAllBytes(path),null,DataProtectionScope.CurrentUser);
        }
        static byte[] Sign(Release release,bool cloud) {
            Contract.Validate(release);
            byte[] payload=Contract.Utf8.GetBytes(Contract.Json.Serialize(release));
            var blob=SigningKey(cloud);
            try {
                using(var rsa=new RSACryptoServiceProvider()) {
                    rsa.PersistKeyInCsp=false;
                    rsa.ImportCspBlob(blob);
                    var signature=rsa.SignData(payload,CryptoConfig.MapNameToOID("SHA256"));
                    var bytes=Contract.Utf8.GetBytes(Contract.Json.Serialize(new Envelope{
                        payload=Convert.ToBase64String(payload),signature=Convert.ToBase64String(signature)}));
                    Contract.Verify(bytes);
                    return bytes;
                }
            } finally {Array.Clear(blob,0,blob.Length);}
        }
        static Package Describe(string file,string from) {
            return new Package{name=Path.GetFileName(file),size=new FileInfo(file).Length,
                sha256=Contract.HashFile(file),from=from};
        }
        static string Generate(string zip,string output,string last,string notes,string expected=null,string previous=null) {
            Contract.Require(File.Exists(zip)&&Path.GetExtension(zip).ToLowerInvariant()==".zip","请选择正式的纯本体 ZIP。");
            Contract.Require(Directory.Exists(output),"请选择保存目录。");
            var old=String.IsNullOrWhiteSpace(last)?null:Contract.Read(last);
            using(var held=File.Open(zip,FileMode.Open,FileAccess.Read,FileShare.Read))
            using(var source=Catalog.Load(zip,true)) {
                var files=source.Files;
                Contract.Require(files.ContainsKey(Contract.VersionFile)&&files.ContainsKey(Contract.Helper),"请选择带在线更新功能的完整本体 ZIP。");
                string version;
                using(var reader=new StreamReader(files[Contract.VersionFile].Open()))version=reader.ReadToEnd().Trim();
                Contract.Require(Contract.VersionPattern.IsMatch(version),"软件版本号无效。");
                if(expected!=null) {
                    Contract.Require(old!=null && old.version==previous && version==expected,
                                     "The tag, build or signed previous release does not match.");
                }
                if(old!=null) Contract.Require(new Version(old.version)<new Version(version),"新版本号必须高于旧版。");
                using(var verify=ZipFile.OpenRead(zip)) {
                    foreach(var entry in verify.Entries) {
                        string name=entry.FullName;
                        Contract.Require(name.StartsWith("VideoVoice/",StringComparison.Ordinal) &&
                            (files.ContainsKey(name.Substring(11))||name=="VideoVoice/models/qwen3-tts-0.6b/LICENSE"),
                            "只能发布纯本体 ZIP，不得包含模型、源码或个人资料。");
                    }
                }
                foreach(var f in files.Values)using(var input=f.Open())f.Hash=Contract.Hash(input);
                var changed=files.Values.ToList();
                if(old!=null) {
                    var hashes=old.files.ToDictionary(f=>f.path,f=>f.sha256,StringComparer.OrdinalIgnoreCase);
                    changed=changed.Where(f=>!hashes.ContainsKey(f.Name)||hashes[f.Name]!=f.Hash).ToList();
                    Contract.Require(changed.Any(f=>f.Name=="VideoVoice.exe"),"请先更新软件版本并重新构建主程序。");
                }
                string dir=Path.Combine(output,"VideoVoice-"+version);
                Contract.Require(!Directory.Exists(dir),"发布目录已存在，请选择其他输出目录。");
                Directory.CreateDirectory(dir);
                string full=Path.Combine(dir,Contract.Name(version,null));
                File.Copy(zip,full,false);
                var r=new Release{product=Contract.Product,version=version,notes=notes.Trim(),
                    published=DateTime.UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ"),full=Describe(full,null),
                    files=files.Values.Select(f=>new FileItem{path=f.Name,size=f.Size,sha256=f.Hash}).ToArray()};
                if(old!=null && changed.Count<files.Count) {
                    string patch=Path.Combine(dir,Contract.Name(version,old.version));
                    using(var outputZip=ZipFile.Open(patch,ZipArchiveMode.Create)) {
                        foreach(var f in changed) {
                            var entry=outputZip.CreateEntry(f.Name,CompressionLevel.Optimal);
                            using(var input=f.Open())using(var stream=entry.Open()) input.CopyTo(stream);
                        }
                    }
                    r.patch=Describe(patch,old.version);
                }
                if(expected!=null) Contract.Require(r.patch!=null,"A delta archive is required for CI.");
                File.WriteAllBytes(Path.Combine(dir,Contract.Filename),Sign(r,expected!=null));
                return dir;
            }
        }
        TextBox zip,last,output,notes;
        Button generate;
        Label state;
        static readonly Color Green=Color.FromArgb(8,127,114);
        Label TextAt(string s,int x,int y,int width,int h) {
            var l=new Label{Text=s,Bounds=new Rectangle(x,y,width,h),TextAlign=ContentAlignment.MiddleLeft};
            Controls.Add(l);return l;
        }
        Button ActionAt(string title,int x,int y,int width,EventHandler click) {
            var b=new Button{Text=title,Bounds=new Rectangle(x,y,width,34),FlatStyle=FlatStyle.Flat,BackColor=Color.White,ForeColor=Green};
            b.FlatAppearance.BorderColor=Color.FromArgb(190,211,213);
            b.Click+=click;Controls.Add(b);return b;
        }
        TextBox Field(string label,int y,string filter) {
            TextAt(label,23,y,180,25);
            var t=new TextBox{Bounds=new Rectangle(26,y+30,494,30)};
            Controls.Add(t);
            ActionAt("选择",531,y+26,75,delegate {
                if(filter==null) {
                    using(var d=new FolderBrowserDialog())if(d.ShowDialog()==DialogResult.OK)t.Text=d.SelectedPath;
                } else using(var d=new OpenFileDialog{Filter=filter})if(d.ShowDialog()==DialogResult.OK)t.Text=d.FileName;
            });
            return t;
        }
        Publisher() {
            Text="VideoVoice · 软件发布助手";
            AutoScaleMode=AutoScaleMode.Dpi;
            Font=new Font("Microsoft YaHei UI",10);
            ClientSize=new Size(638,493);
            FormBorderStyle=FormBorderStyle.FixedDialog;
            MaximizeBox=false; StartPosition=FormStartPosition.CenterScreen;
            BackColor=Color.White;ForeColor=Color.FromArgb(27,48,65);
            Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            TextAt("生成软件更新文件",23,14,570,34).Font=new Font(Font.FontFamily,14,FontStyle.Bold);
            TextAt("仅在本机打包和签名。上次的签名清单用于生成增量包。",23,48,590,25).ForeColor=Green;
            zip=Field("新版纯本体 ZIP",83,"VideoVoice (*.zip)|*.zip");
            last=Field("旧版清单（可选）",150,"VideoVoice.json|VideoVoice.json");
            output=Field("保存到",217,null);
            output.Text=Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
            TextAt("更新说明",23,280,120,28);
            notes=new TextBox{Multiline=true,MaxLength=2000,ScrollBars=ScrollBars.Vertical,Bounds=new Rectangle(26,312,580,79)};
            Controls.Add(notes);
            state=TextAt("本工具不上传文件。",23,402,420,75);
            generate=ActionAt("生成发布文件",463,419,142,Build);
            generate.BackColor=Green;generate.ForeColor=Color.White;
        }
        async void Build(object _,EventArgs e) {
            generate.Enabled=false;state.Text="正在校验并打包…";
            string src=zip.Text.Trim(),dst=output.Text.Trim(),prev=last.Text.Trim(),msg=notes.Text;
            try {string dir=await Task.Run(()=>Generate(src,dst,prev,msg));state.Text="已生成文件，尚未上传。\n"+dir;}
            catch(Exception ex){state.Text=ex.Message;}
            finally {generate.Enabled=true;}
        }
        [STAThread]
        static int Main(string[] args) {
            if(args.Length>0) {
                try {
                    if(args.Length==7 && args[0]=="--pack-ci") {
                        Generate(args[1],args[2],args[3],args[4],args[5],args[6]);
                        return 0;
                    }
                    if(args.Length!=5 || args[0]!="--pack")return 2;
                    Generate(args[1],args[2],args[3]=="-"?"":args[3],args[4]); return 0;
                }catch(Exception e){using(var s=Console.OpenStandardError()){byte[] b=Contract.Utf8.GetBytes(e.Message);s.Write(b,0,b.Length);}return 1;}
            }
            Application.EnableVisualStyles();
            Application.Run(new Publisher());return 0;
        }
    }
}
