using System;
using System.Diagnostics;
using System.Linq;
using System.Speech.Recognition;

// The only output is an exit code. Audio and transcripts never leave this process.
internal class Wake {
    public static int Main(string[] args) {
        try {
            var engines = SpeechRecognitionEngine.InstalledRecognizers();
            var info = engines.FirstOrDefault(x => x.Culture.Name == "zh-CN")
                    ?? engines.FirstOrDefault(x => x.Culture.Name == "en-US");
            if (info == null || args.Length != 1) return 2;
            using (var engine = new SpeechRecognitionEngine(info)) {
                var choices = info.Culture.Name == "zh-CN"
                    ? new Choices("贾维斯", "你好贾维斯", "嘿贾维斯", "贾维丝") : new Choices("Hey Jarvis", "Jarvis", "Hi Jarvis");
                var grammar = new GrammarBuilder { Culture = info.Culture };
                grammar.Append(choices);
                engine.LoadGrammar(new Grammar(grammar));
                if (args[0] == "test") {
                    Console.WriteLine(info.Culture.Name);
                    return 0;
                }
                using (var owner = Process.GetProcessById(int.Parse(args[0]))) {
                    engine.SetInputToDefaultAudioDevice();
                    while (!owner.HasExited) {
                        var match = engine.Recognize(TimeSpan.FromSeconds(3));
                        if (match != null && match.Confidence >= 0.72) return 10;
                    }
                }
            }
            return 0;
        } catch (Exception e) {
            if (args.Length == 1 && args[0] == "test") Console.Error.WriteLine(e.GetType().Name+" "+e.Message);
            return 3;
        }
    }
}
