using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Collections.Generic;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using VideoVoice.Distribution;

namespace VideoVoice.Releases {
    sealed class FileItem {
        public string path { get; set; }
        public string sha256 { get; set; }
        public long size { get; set; }
    }
    sealed class Package {
        public string name { get; set; }
        public long size { get; set; }
        public string sha256 { get; set; }
        public string from { get; set; }
    }
    sealed class Release {
        public string product { get; set; }
        public string version { get; set; }
        public string notes { get; set; }
        public string published { get; set; }
        public Package full { get; set; }
        public Package patch { get; set; }
        public FileItem[] files { get; set; }
    }
    sealed class Envelope {
        public string payload { get; set; }
        public string signature { get; set; }
    }
    static class Contract {
        internal const string Product="VideoVoice-win-x64-stable-v1";
        internal const string Filename="VideoVoice.json";
        internal const string VersionFile="backends/version.txt";
        internal const string Helper="backends/VideoVoice.Update.exe";
        internal const int Limit=2*1024*1024;
        internal static readonly Encoding Utf8=new UTF8Encoding(false,true);
        internal static readonly JavaScriptSerializer Json=new JavaScriptSerializer{MaxJsonLength=Limit,RecursionLimit=16};
        internal static readonly Regex VersionPattern=new Regex(@"\A(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})\.(0|[1-9][0-9]{0,4})\z");
        static readonly Regex Hex=new Regex(@"\A[0-9a-f]{64}\z");
        internal static void Require(bool ok,string text) {if(!ok)throw new InvalidDataException(text);}
        internal static void NoLink(string path) {
            try {Require((File.GetAttributes(path)&FileAttributes.ReparsePoint)==0,"不允许文件链接。");}
            catch(FileNotFoundException){} catch(DirectoryNotFoundException){}
        }
        internal static string Join(string root,string path) {
            Require(!String.IsNullOrEmpty(path) && !Path.IsPathRooted(path),"路径无效。");
            string temp=Path.GetFullPath(root);
            NoLink(temp);
            foreach(string piece in path.Split('/')) {
                Require(piece!="" && piece!="." && piece!=".." && piece.IndexOfAny(Path.GetInvalidFileNameChars())<0,"路径不安全。");
                temp=Path.Combine(temp,piece);
                NoLink(temp);
            }
            return temp;
        }
        internal static string Hash(Stream stream) {
            using(var h=SHA256.Create())
                return BitConverter.ToString(h.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
        }
        internal static string HashFile(string path) {using(var f=File.OpenRead(path))return Hash(f);}
        internal static bool Match(string file,FileItem item) {
            return File.Exists(file)&&new FileInfo(file).Length==item.size && HashFile(file)==item.sha256;
        }
        internal static string Name(string version,string from) {
            return "VideoVoice-"+(String.IsNullOrEmpty(from)?"":from+"-to-")+version+"-win-x64.zip";
        }
        static void CheckPackage(Package a,string version,bool patch) {
            Require(a!=null && a.size>0 && a.size<1024L*1024*1024 && Hex.IsMatch(a.sha256),"更新包信息错误。");
            if(patch)Require(VersionPattern.IsMatch(a.from) && new Version(a.from)<new Version(version),"增量包版本错误。");
            else Require(String.IsNullOrEmpty(a.from),"完整包版本错误。");
            Require(a.name==Name(version,a.from),"文件名不匹配。");
        }
        internal static void Validate(Release r) {
            Require(r!=null && r.product==Product && VersionPattern.IsMatch(r.version),"软件或版本不匹配。");
            CheckPackage(r.full,r.version,false);
            if(r.patch!=null) CheckPackage(r.patch,r.version,true);
            Require(r.notes!=null && r.notes.Length<=2400 && r.files!=null && r.files.Length<=5000,"版本说明或文件清单无效。");
            var files=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            long total=0;
            foreach(var item in r.files) {
                Require(Catalog.Allowed(item.path) && !item.path.StartsWith("models/",StringComparison.Ordinal)
                      && files.Add(item.path) && Hex.IsMatch(item.sha256) && item.size>=0
                      && item.size<=1024L*1024*1024,"更新清单中存在非法文件。");
                total+=item.size;
            }
            Require(total<2L*1024*1024*1024 && files.Contains("VideoVoice.exe") &&
                    files.Contains(Helper) && files.Contains(VersionFile) &&
                    files.Any(f=>f.StartsWith("runtime/")),"版本缺少主程序、升级工具或运行库。");
        }
        internal static Release Verify(byte[] bytes) {
            Require(bytes.Length>0 && bytes.Length<=Limit,"清单长度异常。");
            var doc=Json.Deserialize<Envelope>(Utf8.GetString(bytes));
            byte[] data=Convert.FromBase64String(doc.payload);
            using(var key=new RSACryptoServiceProvider())
            using(var xml=new StreamReader(Assembly.GetExecutingAssembly().GetManifestResourceStream("release-public.xml"))) {
                key.PersistKeyInCsp=false;
                key.FromXmlString(xml.ReadToEnd());
                Require(key.VerifyData(data,CryptoConfig.MapNameToOID("SHA256"),Convert.FromBase64String(doc.signature)),
                        "发布签名核验失败，请检查更新源。");
            }
            var r=Json.Deserialize<Release>(Utf8.GetString(data));
            Validate(r);
            return r;
        }
        internal static Release Read(string path) {
            NoLink(path);
            Require(new FileInfo(path).Length<=Limit,"清单过大。");
            return Verify(File.ReadAllBytes(path));
        }
    }
}
