# Windows OCR. Input and output travel over pipes only.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Foundation,ContentType=WindowsRuntime]
$convert = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation' + [char]96 + '1'
} | Select-Object -First 1
function Wait-VisionResult($operation,[type]$type) {
    $task = $convert.MakeGenericMethod($type).Invoke($null,@($operation))
    $task.GetAwaiter().GetResult()
}
$stream = [Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
$writer = [Windows.Storage.Streams.DataWriter]::new($stream)
$writer.WriteBytes([Convert]::FromBase64String([Console]::ReadLine()))
$null = Wait-VisionResult $writer.StoreAsync() ([uint32])
$null = $writer.DetachStream()
$stream.Seek(0)
$decoder = Wait-VisionResult ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Wait-VisionResult $decoder.GetSoftwareBitmapAsync() ([Windows.Graphics.Imaging.SoftwareBitmap])
$lang = [Console]::ReadLine()
$language = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | Where-Object { $_.LanguageTag.StartsWith($lang) } | Select-Object -First 1
if ($language) { $engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language) }
else { $engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if (-not $engine) { throw 'OCR unavailable' }
$ocr=Wait-VisionResult $engine.RecognizeAsync($bitmap) ([Windows.Media.Ocr.OcrResult])
$rows=@(foreach ($line in $ocr.Lines) {
    $boxes=@($line.Words | ForEach-Object { $_.BoundingRect })
    $left=($boxes.X | Measure-Object -Minimum).Minimum
    $top=($boxes.Y | Measure-Object -Minimum).Minimum
    $right=($boxes | ForEach-Object { $_.X+$_.Width } | Measure-Object -Maximum).Maximum
    $bottom=($boxes | ForEach-Object { $_.Y+$_.Height } | Measure-Object -Maximum).Maximum
    @{text=$line.Text;box=@($left,$top,$right,$bottom)}
})
ConvertTo-Json -Compress -Depth 5 -InputObject @{language=$engine.RecognizerLanguage.LanguageTag;lines=$rows}
