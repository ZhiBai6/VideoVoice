// VideoVoice offline distribution helper. Build for .NET Framework 4.7.2 or later.
using System;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Globalization;
using System.Linq;
using System.Collections.Generic;
using System.Text;
using System.Text.RegularExpressions;

namespace VideoVoice.Distribution {
    sealed class Entry {
        internal string Name, Hash;
        internal long Size;
        internal Func<Stream> Open;
        internal bool IsModel { get { return Name.StartsWith("models/", StringComparison.Ordinal); } }
    }

    sealed class Catalog : IDisposable {
        internal readonly SortedDictionary<string, Entry> Files =
            new SortedDictionary<string,Entry>(StringComparer.OrdinalIgnoreCase);
        private ZipArchive archive;
        static readonly Encoding UTF8 = new UTF8Encoding(false,true);
        static readonly Regex Hex = new Regex(@"^[a-f0-9]{64}$");
        const string Marker = "VideoVoice-List-1";
        const long MaxBytes = 16L*1024*1024*1024;
        private long total;

        internal static Catalog Builtin(string key) {
            using (var input = Assembly.GetExecutingAssembly().GetManifestResourceStream(key+".vvlist")) {
                if(input==null) throw new InvalidDataException("找不到预置版本清单。");
                return Read(input);
            }
        }

        internal static bool Allowed(string name) {
            if(name.Length>350 || name.IndexOf('\\')>=0 || name.IndexOf(':')>=0 ||
                name.Any(c=>char.IsControl(c))) return false;
            if(name=="VideoVoice.exe" || name=="使用说明.txt") return true;
            if(!name.StartsWith("runtime/",StringComparison.Ordinal) &&
               !name.StartsWith("models/",StringComparison.Ordinal) &&
               !name.StartsWith("backends/",StringComparison.Ordinal)) return false;
            foreach(string part in name.Split('/')) {
                if(String.IsNullOrWhiteSpace(part) || part.EndsWith(" ") || part.EndsWith(".") ||
                   part.IndexOfAny(Path.GetInvalidFileNameChars())>=0 ||
                   Regex.IsMatch(part,@"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)",RegexOptions.IgnoreCase))
                    return false;
            }
            return !Regex.IsMatch(name,@"\.(sqlite|db|mp3|wav|log|srt|pcm|vvpack|flac|bak|pyc|vvlist)$", RegexOptions.IgnoreCase);
        }

        void Add(Entry f) {
            // Model weights are managed separately by the client. Never include them in a patch.
            if(f.Name.StartsWith("models/",StringComparison.Ordinal)) return;
            if(!Allowed(f.Name) || Files.ContainsKey(f.Name) || Files.Count>=30000 ||
               f.Size<0 || f.Size>MaxBytes-total)
                throw new InvalidDataException("清单或压缩包包含重复、过大或不允许的文件。");
            Files.Add(f.Name,f);
            total+=f.Size;
        }

        void Validate(bool full) {
            if(!Files.ContainsKey("VideoVoice.exe") ||
               !Files.Keys.Any(n=>n.StartsWith("runtime/")) ||
               !Files.Keys.Any(n=>n.StartsWith("backends/")))
                throw new InvalidDataException("请选择 VideoVoice 完整目录、完整 ZIP 或有效版本清单。更新包不能用作完整包。");
            if(full && !Files.Keys.Any(n=>n.StartsWith("backends/")))
                throw new InvalidDataException("新版缺少 backends 文件夹，请选择完整的 VideoVoice。");
        }

        static Catalog Read(Stream source) {
            if(source.Length>8*1024*1024) throw new InvalidDataException("版本清单过大。");
            var result=new Catalog();
            using(var r=new StreamReader(source,UTF8)) {
                if(r.ReadLine()!=Marker) throw new InvalidDataException("不是 VideoVoice 版本清单。");
                string line;
                while((line=r.ReadLine())!=null) {
                    var a=line.Split('\t');
                    long size;
                    if(a.Length!=3 || !Hex.IsMatch(a[0]) || !Int64.TryParse(a[1],NumberStyles.None,CultureInfo.InvariantCulture,out size))
                        throw new InvalidDataException("版本清单损坏。请重新导出。");
                    result.Add(new Entry{Name=a[2],Size=size,Hash=a[0]});
                }
            }
            result.Validate(false);
            return result;
        }

        internal void Save(string path) {
            using(var f=new FileStream(path,FileMode.CreateNew,FileAccess.Write))
            using(var w=new StreamWriter(f,UTF8)) {
                w.WriteLine(Marker);
                foreach(Entry item in Files.Values) {
                    if(item.Hash==null) throw new InvalidDataException("清单尚未完成校验。");
                    w.WriteLine(item.Hash+"\t"+item.Size.ToString(CultureInfo.InvariantCulture)+"\t"+item.Name);
                }
            }
        }

        static void NoLink(string path) {
            if((File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)
                throw new IOException("不读取文件链接。请使用正常解压的 VideoVoice 文件夹。");
        }

        void DirectorySource(string path,bool full) {
            // Never recursively include arbitrary files from a user's installation.
            // This catalog comes from the verified stock distribution, not a supplied list.
            string root=Path.GetFullPath(path);
            if(File.Exists(root) && String.Equals(Path.GetFileName(root),"VideoVoice.exe",StringComparison.OrdinalIgnoreCase))
                root=Path.GetDirectoryName(root);
            if(!Directory.Exists(root)) throw new InvalidDataException("请选择 VideoVoice.exe 或完整 ZIP。");
            NoLink(root);
            var known=Builtin(full ? "lite" : "clone");
            var names=new HashSet<string>(known.Files.Keys,StringComparer.OrdinalIgnoreCase);
            foreach(string extra in new[]{"backends/VideoVoice.Update.exe","backends/version.txt"})
                if(File.Exists(Path.Combine(root,extra))) names.Add(extra);
            foreach(string name in names) {
                string file=root;
                foreach(string segment in name.Split('/')) {
                    file=Path.Combine(file,segment);
                    if(File.Exists(file)||Directory.Exists(file)) NoLink(file);
                }
                if(!File.Exists(file)) {
                    if(full) throw new InvalidDataException("新版目录缺少 "+name+"。请改用完整的新版 ZIP。");
                    continue;
                }
                var captured=file;
                Add(new Entry{Name=name,Size=new FileInfo(file).Length,Open=()=>File.OpenRead(captured)});
            }
            if(full) {
                // A future release may add new runtime or model files. Require its official full ZIP
                // instead of silently dropping unknown dependencies or sending private files.
                foreach(string sub in new[]{"backends","runtime"}) {
                    var pending=new Stack<string>();
                    pending.Push(Path.Combine(root,sub));
                    while(pending.Count>0) {
                        foreach(string child in Directory.EnumerateFileSystemEntries(pending.Pop())) {
                            NoLink(child);
                            if(Directory.Exists(child)) { pending.Push(child); continue; }
                            string relative=child.Substring(root.TrimEnd('\\').Length+1).Replace('\\','/');
                            if(!names.Contains(relative))
                                throw new InvalidDataException("运行目录有清单之外的文件，为防遗漏新组件或带入私人文件，请改用正式的新版完整 ZIP。");
                        }
                    }
                }
            }
        }

        void ZipSource(string path) {
            archive=ZipFile.OpenRead(path);
            foreach(var member in archive.Entries) {
                if(member.FullName.EndsWith("/")) continue;
                string name=member.FullName.Replace('\\','/');
                if(name.StartsWith("VideoVoice/",StringComparison.Ordinal)) name=name.Substring(11);
                var entry=member;
                Add(new Entry{Name=name,Size=entry.Length,Open=()=>entry.Open()});
            }
        }

        internal static Catalog Load(string path,bool full) {
            if(!full && (path=="@speed" || path=="@three" || path=="@clone" || path=="@lite"))
                return Builtin(path.Substring(1));
            string ext=Path.GetExtension(path).ToLowerInvariant();
            if(!full && ext==".vvlist") {
                using(var stream=File.OpenRead(path)) return Read(stream);
            }
            var result=new Catalog();
            try {
                if(ext==".zip") result.ZipSource(path);
                else result.DirectorySource(path,full);
                result.Validate(full);
                return result;
            } catch { result.Dispose(); throw; }
        }
        public void Dispose() { if(archive!=null) archive.Dispose(); }
    }
}
