import { useCallback } from 'react'
import { soundOf } from './api'
import { useUser } from './store'

export type Language = 'en' | 'hi' | 'gu'
/** Each name is in its own script, so people can find theirs. */
export const LANGUAGES: Record<Language, string> = { en: 'English', hi: 'हिन्दी', gu: 'ગુજરાતી' }

/** The English text is the key. Anything without a translation stays in English. */
const WORDS: Record<Exclude<Language, 'en'>, Record<string, string>> = {
  hi: {
    'Criminal defence': 'आपराधिक बचाव',
    'Cyber crime': 'साइबर अपराध',
    'Cheque bounce': 'चेक बाउंस',
    'Domestic violence': 'घरेलू हिंसा',
    'Drug offences': 'नशीले पदार्थ के मामले',
    'Child protection': 'बाल सुरक्षा',
    'Financial crime': 'वित्तीय अपराध',
    'Road accidents': 'सड़क दुर्घटना',
    'Divorce and family': 'तलाक और परिवार',
    'Property and land': 'ज़मीन और संपत्ति',
    'Rent and tenancy': 'किराया और किरायेदारी',
    'Work and salary': 'नौकरी और वेतन',
    'Consumer complaints': 'उपभोक्ता शिकायत',
    'Tax and GST': 'टैक्स और जीएसटी',
    'Company law': 'कंपनी कानून',
    'Trademark and copyright': 'ट्रेडमार्क और कॉपीराइट',
    'Loans and recovery': 'कर्ज़ और वसूली',
    'Wills and inheritance': 'वसीयत और विरासत',
    'Visa and passport': 'वीज़ा और पासपोर्ट',
    'Government and RTI': 'सरकारी मामले और RTI',
    'Lawyers': 'वकील',
    'Find a lawyer': 'वकील खोजें',
    'Lawyer assistant': 'वकील सहायक',
    'Browse all': 'पूरी सूची',
    'My requests': 'मेरे अनुरोध',
    'Describe your problem and city, or ask about a lawyer': 'अपनी समस्या और शहर बताएँ, या किसी वकील के बारे में पूछें',
    'My landlord in Pune will not return my deposit': 'पुणे में मेरा मकान मालिक जमा राशि वापस नहीं कर रहा',
    'I lost money in a UPI fraud, I live in Surat': 'यूपीआई धोखाधड़ी में मेरे पैसे गए, मैं सूरत में रहता हूँ',
    'Which divorce lawyers in Delhi meet online?': 'दिल्ली में तलाक के कौन से वकील ऑनलाइन मिलते हैं?',
    'What can I ask?': 'मैं क्या पूछ सकता हूँ?',
    'See profile': 'प्रोफ़ाइल देखें',
    'Looking for a lawyer': 'वकील खोज रहे हैं',
    'Past cases': 'पुराने मामले',
    'Reviews': 'समीक्षाएँ',
    'won': 'जीता',
    'lost': 'हारा',
    'settled': 'समझौता',
    'partly won': 'आंशिक जीत',
    'ongoing': 'जारी',
    'Send request': 'अनुरोध भेजें',
    'Start again': 'फिर से शुरू करें',
    Home: 'होम', Ask: 'पूछें', Documents: 'दस्तावेज़', Analyse: 'जाँच', Search: 'खोज', Settings: 'सेटिंग',
    Conversations: 'बातचीत', 'New conversation': 'नई बातचीत', 'Your questions are kept here.': 'आपके सवाल यहाँ रहते हैं।',
    'What do you want to know?': 'आप क्या जानना चाहते हैं?',
    'Ask about your documents or Indian law': 'अपने दस्तावेज़ों या भारतीय कानून के बारे में पूछें', 'Ask about Indian law now, or add a document to ask about it.': 'अभी भारतीय कानून के बारे में पूछें, या दस्तावेज़ जोड़कर उसके बारे में पूछें।', 'What is the punishment for theft?': 'चोरी की क्या सज़ा है?', 'My cheque bounced. What can I do?': 'मुझे मिला चेक बाउंस हो गया। मैं क्या करूँ?', 'How do I get bail?': 'ज़मानत कैसे मिलती है?', 'Find a lawyer for this': 'इसके लिए वकील खोजें', 'Find a lawyer for this problem:': 'इस समस्या के लिए वकील खोजें:', 'Looking up Indian law': 'भारतीय कानून देखा जा रहा है', 'Ask a follow-up question': 'आगे का सवाल पूछें',
    'All documents': 'सभी दस्तावेज़', 'No documents yet': 'अभी कोई दस्तावेज़ नहीं', 'Web on': 'वेब चालू', 'Web off': 'वेब बंद',
    'Ask by voice': 'बोलकर पूछें', 'Stop recording': 'रिकॉर्डिंग रोकें',
    Sources: 'स्रोत', Copy: 'कॉपी', Copied: 'कॉपी हुआ', 'Read aloud': 'सुनें', 'Stop reading': 'रोकें', 'Jump to': 'सीधे जाएँ',
    Thinking: 'सोच रहे हैं', Planning: 'सोच रहे हैं', 'Writing the answer': 'जवाब लिख रहे हैं',
    'Try again': 'फिर कोशिश करें', 'This question was not answered': 'इस सवाल का जवाब नहीं मिल सका',
    'Recent documents': 'हाल के दस्तावेज़', 'Recent conversations': 'हाल की बातचीत', 'Work on a document': 'दस्तावेज़ पर काम करें',
    'Add documents': 'दस्तावेज़ जोड़ें', 'Add your first document': 'अपना पहला दस्तावेज़ जोड़ें',
    'What is this document, and who is it between?': 'यह दस्तावेज़ क्या है, और किनके बीच है?',
    'What do I have to do, and by when?': 'मुझे क्या करना है, और कब तक?',
    'What happens if either side ends it early?': 'अगर कोई इसे समय से पहले खत्म करे तो क्या होगा?',
  },
  gu: {
    'Criminal defence': 'ફોજદારી બચાવ',
    'Cyber crime': 'સાયબર ગુનો',
    'Cheque bounce': 'ચેક બાઉન્સ',
    'Domestic violence': 'ઘરેલું હિંસા',
    'Drug offences': 'નશીલા પદાર્થના કેસ',
    'Child protection': 'બાળ સુરક્ષા',
    'Financial crime': 'નાણાકીય ગુનો',
    'Road accidents': 'માર્ગ અકસ્માત',
    'Divorce and family': 'છૂટાછેડા અને પરિવાર',
    'Property and land': 'જમીન અને મિલકત',
    'Rent and tenancy': 'ભાડું અને ભાડૂઆત',
    'Work and salary': 'નોકરી અને પગાર',
    'Consumer complaints': 'ગ્રાહક ફરિયાદ',
    'Tax and GST': 'ટેક્સ અને જીએસટી',
    'Company law': 'કંપની કાયદો',
    'Trademark and copyright': 'ટ્રેડમાર્ક અને કૉપિરાઇટ',
    'Loans and recovery': 'લોન અને વસૂલાત',
    'Wills and inheritance': 'વસિયત અને વારસો',
    'Visa and passport': 'વિઝા અને પાસપોર્ટ',
    'Government and RTI': 'સરકારી બાબતો અને RTI',
    'Lawyers': 'વકીલ',
    'Find a lawyer': 'વકીલ શોધો',
    'Lawyer assistant': 'વકીલ સહાયક',
    'Browse all': 'આખી યાદી',
    'My requests': 'મારી વિનંતીઓ',
    'Describe your problem and city, or ask about a lawyer': 'તમારી સમસ્યા અને શહેર જણાવો, અથવા વકીલ વિશે પૂછો',
    'My landlord in Pune will not return my deposit': 'પુણેમાં મારો મકાનમાલિક ડિપોઝિટ પાછી આપતો નથી',
    'I lost money in a UPI fraud, I live in Surat': 'યુપીઆઈ છેતરપિંડીમાં મારા પૈસા ગયા, હું સુરતમાં રહું છું',
    'Which divorce lawyers in Delhi meet online?': 'દિલ્હીમાં છૂટાછેડાના કયા વકીલ ઓનલાઇન મળે છે?',
    'What can I ask?': 'હું શું પૂછી શકું?',
    'See profile': 'પ્રોફાઇલ જુઓ',
    'Looking for a lawyer': 'વકીલ શોધી રહ્યા છીએ',
    'Past cases': 'જૂના કેસ',
    'Reviews': 'સમીક્ષાઓ',
    'won': 'જીત્યો',
    'lost': 'હાર્યો',
    'settled': 'સમાધાન',
    'partly won': 'આંશિક જીત',
    'ongoing': 'ચાલુ',
    'Send request': 'વિનંતી મોકલો',
    'Start again': 'ફરી શરૂ કરો',
    Home: 'હોમ', Ask: 'પૂછો', Documents: 'દસ્તાવેજો', Analyse: 'તપાસ', Search: 'શોધ', Settings: 'સેટિંગ',
    Conversations: 'વાતચીત', 'New conversation': 'નવી વાતચીત', 'Your questions are kept here.': 'તમારા સવાલો અહીં રહે છે.',
    'What do you want to know?': 'તમે શું જાણવા માંગો છો?',
    'Ask about your documents or Indian law': 'તમારા દસ્તાવેજો અથવા ભારતીય કાયદા વિશે પૂછો', 'Ask about Indian law now, or add a document to ask about it.': 'હમણાં ભારતીય કાયદા વિશે પૂછો, અથવા દસ્તાવેજ ઉમેરીને તેના વિશે પૂછો.', 'What is the punishment for theft?': 'ચોરીની શું સજા છે?', 'My cheque bounced. What can I do?': 'મને મળેલો ચેક બાઉન્સ થયો. હું શું કરું?', 'How do I get bail?': 'જામીન કેવી રીતે મળે?', 'Find a lawyer for this': 'આ માટે વકીલ શોધો', 'Find a lawyer for this problem:': 'આ સમસ્યા માટે વકીલ શોધો:', 'Looking up Indian law': 'ભારતીય કાયદો જોવાઈ રહ્યો છે', 'Ask a follow-up question': 'આગળનો સવાલ પૂછો',
    'All documents': 'બધા દસ્તાવેજો', 'No documents yet': 'હજી કોઈ દસ્તાવેજ નથી', 'Web on': 'વેબ ચાલુ', 'Web off': 'વેબ બંધ',
    'Ask by voice': 'બોલીને પૂછો', 'Stop recording': 'રેકોર્ડિંગ રોકો',
    Sources: 'સ્ત્રોત', Copy: 'કૉપિ', Copied: 'કૉપિ થયું', 'Read aloud': 'સાંભળો', 'Stop reading': 'રોકો', 'Jump to': 'સીધા જાઓ',
    Thinking: 'વિચારી રહ્યા છીએ', Planning: 'વિચારી રહ્યા છીએ', 'Writing the answer': 'જવાબ લખી રહ્યા છીએ',
    'Try again': 'ફરી પ્રયાસ કરો', 'This question was not answered': 'આ સવાલનો જવાબ મળી શક્યો નહીં',
    'Recent documents': 'તાજેતરના દસ્તાવેજો', 'Recent conversations': 'તાજેતરની વાતચીત', 'Work on a document': 'દસ્તાવેજ પર કામ કરો',
    'Add documents': 'દસ્તાવેજ ઉમેરો', 'Add your first document': 'તમારો પહેલો દસ્તાવેજ ઉમેરો',
    'What is this document, and who is it between?': 'આ દસ્તાવેજ શું છે, અને કોની વચ્ચે છે?',
    'What do I have to do, and by when?': 'મારે શું કરવાનું છે, અને ક્યાં સુધીમાં?',
    'What happens if either side ends it early?': 'જો કોઈ તેને વહેલું સમાપ્ત કરે તો શું થાય?',
  },
}

/** The server's name for a type of case, as people would say it. */
export const AREAS: Record<string, string> = {
  criminal_defence: 'Criminal defence',
  cyber_crime: 'Cyber crime',
  cheque_bounce: 'Cheque bounce',
  domestic_violence: 'Domestic violence',
  drug_offences: 'Drug offences',
  child_protection: 'Child protection',
  white_collar_crime: 'Financial crime',
  motor_accident: 'Road accidents',
  divorce_family: 'Divorce and family',
  property: 'Property and land',
  tenancy: 'Rent and tenancy',
  employment: 'Work and salary',
  consumer: 'Consumer complaints',
  tax_gst: 'Tax and GST',
  corporate: 'Company law',
  intellectual_property: 'Trademark and copyright',
  banking_recovery: 'Loans and recovery',
  wills_succession: 'Wills and inheritance',
  immigration: 'Visa and passport',
  public_law: 'Government and RTI',
}

export function useWords() {
  const { language } = useUser()
  return useCallback((text: string) => (language === 'en' ? text : (WORDS[language][text] ?? text)), [language])
}

/** The language an answer is written in, from its letters. */
export const languageOf = (text: string): Language => {
  const count = (letters: RegExp) => text.match(letters)?.length ?? 0
  const hi = count(/[\u0900-\u097f]/g)
  const gu = count(/[\u0a80-\u0aff]/g)
  return Math.max(hi, gu) < 3 ? 'en' : hi >= gu ? 'hi' : 'gu'
}

const voices = () => new Promise<SpeechSynthesisVoice[]>((done) => {
  if (!('speechSynthesis' in window)) return done([])
  const ready = speechSynthesis.getVoices()
  if (ready.length) return done(ready)
  const finish = () => done(speechSynthesis.getVoices())
  speechSynthesis.addEventListener('voiceschanged', finish, { once: true })
  setTimeout(finish, 700)
})

let stop = () => {}
export const stopReading = () => stop()

/** Uses a voice on the device if it has one for the language, and the server's voice if not. */
export async function readAloud(text: string, onEnd: () => void): Promise<void> {
  stop()
  // Browsers only allow sound that starts from a click, so this comes before any waiting.
  const context = new AudioContext()
  let active = true
  let reader: Awaited<ReturnType<typeof soundOf>> | undefined
  const end = () => {
    if (!active) return
    active = false
    if ('speechSynthesis' in window) speechSynthesis.cancel()
    void reader?.cancel().catch(() => {})
    void context.close()
    onEnd()
  }
  stop = end
  try {
    const language = languageOf(text)
    const voice = (await voices()).find((item) => item.lang.toLowerCase().startsWith(language))
    if (!active) return
    if (voice) return readOnDevice(text, voice, end)
    reader = await soundOf(text)
    if (!active) return void reader.cancel()
    await play(context, reader, () => active, end)
  } catch (error) {
    if (!active) return // stopped by the user
    end()
    throw error
  }
}

/** Sentence by sentence, because browsers cut off long speech. */
function readOnDevice(text: string, voice: SpeechSynthesisVoice, onEnd: () => void) {
  const parts = text.split(/(?<=[.!?।])\s+|\n+/).filter((part) => /[\p{L}\p{N}]/u.test(part))
  if (!parts.length) onEnd()
  parts.forEach((part, index) => {
    const speech = new SpeechSynthesisUtterance(part)
    speech.lang = voice.lang
    speech.voice = voice
    speech.onerror = onEnd
    if (index === parts.length - 1) speech.onend = onEnd
    speechSynthesis.speak(speech)
  })
}

const RATE = 24000

/** Plays 16-bit sound piece by piece, each one starting when the one before it ends. */
async function play(context: AudioContext, reader: ReadableStreamDefaultReader<Uint8Array>, isActive: () => boolean, onEnd: () => void) {
  let waiting = new Uint8Array(0)
  let at = 0
  let last: AudioBufferSourceNode | undefined
  while (true) {
    const { value, done } = await reader.read()
    if (!isActive()) return
    if (value) {
      const joined = new Uint8Array(waiting.length + value.length)
      joined.set(waiting)
      joined.set(value, waiting.length)
      waiting = joined
    }
    if (waiting.length >= RATE / 2 || (done && waiting.length > 1)) {
      const samples = new DataView(waiting.buffer, 0, waiting.length - (waiting.length % 2))
      const buffer = context.createBuffer(1, samples.byteLength / 2, RATE)
      const channel = buffer.getChannelData(0)
      for (let i = 0; i < channel.length; i++) channel[i] = samples.getInt16(i * 2, true) / 32768
      waiting = waiting.slice(samples.byteLength)
      last = context.createBufferSource()
      last.buffer = buffer
      last.connect(context.destination)
      at = Math.max(at, context.currentTime + 0.1)
      last.start(at)
      at += buffer.duration
    }
    if (done) break
  }
  if (last) last.onended = onEnd
  else onEnd()
}
