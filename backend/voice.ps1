param([ValidateSet('check_dictation','check_call','listen','note_listen','speak')][string]$Action)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$culture = [cultureinfo]'zh-CN'
if ($Action.StartsWith('check')) {
    if (!([System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() | Where-Object { $_.Culture.Name -eq $culture.Name })) {
        throw 'Missing Mandarin recognizer'
    }
    if ($Action -eq 'check_dictation') { exit 0 }
}
$inputStream = [IO.MemoryStream]::new()
$stdout = [Console]::OpenStandardOutput()
try {
    [Console]::OpenStandardInput().CopyTo($inputStream)
    $inputStream.Position = 0
    if ($Action -eq 'listen' -or $Action -eq 'note_listen') {
        $format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
        $recognizer = [System.Speech.Recognition.SpeechRecognitionEngine]::new($culture)
        try {
            $recognizer.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
            $recognizer.SetInputToAudioStream($inputStream, $format)
            if ($Action -eq 'note_listen') {
                $parts = @()
                while ($null -ne ($segment = $recognizer.Recognize())) {
                    if ($segment.Text) { $parts += @{second=[int][math]::Floor($segment.Audio.AudioPosition.TotalSeconds);text=$segment.Text} }
                }
                $bytes = [Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -InputObject $parts -Compress))
                $stdout.Write($bytes, 0, $bytes.Length)
                return
            }
            $result = $recognizer.Recognize()
            if ($result) {
                $bytes = [Text.Encoding]::UTF8.GetBytes($result.Text)
                $stdout.Write($bytes, 0, $bytes.Length)
            }
        } finally { $recognizer.Dispose() }
    } else {
        $speaker = [System.Speech.Synthesis.SpeechSynthesizer]::new()
        try {
            $voice = $speaker.GetInstalledVoices($culture) | Where-Object { $_.Enabled } | Select-Object -First 1
            if (!$voice) { throw 'Missing Mandarin voice' }
            $speaker.SelectVoice($voice.VoiceInfo.Name)
            if ($Action -eq 'speak') {
                $waveStream = [IO.MemoryStream]::new()
                try {
                    $speaker.SetOutputToWaveStream($waveStream)
                    $speaker.Speak([Text.Encoding]::UTF8.GetString($inputStream.ToArray()))
                    $speaker.SetOutputToNull()
                    $waveStream.Position = 0
                    $waveStream.CopyTo($stdout)
                } finally { $waveStream.Dispose() }
            }
        } finally { $speaker.Dispose() }
    }
} finally { $inputStream.Dispose() }
