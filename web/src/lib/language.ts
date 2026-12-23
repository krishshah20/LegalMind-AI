import { useCallback } from 'react'
import { useUser } from './store'

export type Language = 'en' | 'hi' | 'gu'
/** Each name is in its own script, so people can find theirs. */
export const LANGUAGES: Record<Language, string> = { en: 'English', hi: 'हिन्दी', gu: 'ગુજરાતી' }

/** The English text is the key. Anything without a translation stays in English. */
const WORDS: Record<Exclude<Language, 'en'>, Record<string, string>> = {
  hi: {
    Home: 'होम', Ask: 'पूछें', Documents: 'दस्तावेज़', Analyse: 'जाँच', Search: 'खोज', Settings: 'सेटिंग',
    Conversations: 'बातचीत', 'New conversation': 'नई बातचीत', 'Your questions are kept here.': 'आपके सवाल यहाँ रहते हैं।',
    'What do you want to know?': 'आप क्या जानना चाहते हैं?',
    'Ask about your documents': 'अपने दस्तावेज़ों के बारे में पूछें', 'Ask a follow-up question': 'आगे का सवाल पूछें',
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
    Home: 'હોમ', Ask: 'પૂછો', Documents: 'દસ્તાવેજો', Analyse: 'તપાસ', Search: 'શોધ', Settings: 'સેટિંગ',
    Conversations: 'વાતચીત', 'New conversation': 'નવી વાતચીત', 'Your questions are kept here.': 'તમારા સવાલો અહીં રહે છે.',
    'What do you want to know?': 'તમે શું જાણવા માંગો છો?',
    'Ask about your documents': 'તમારા દસ્તાવેજો વિશે પૂછો', 'Ask a follow-up question': 'આગળનો સવાલ પૂછો',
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
  const ready = speechSynthesis.getVoices()
  if (ready.length) return done(ready)
  const finish = () => done(speechSynthesis.getVoices())
  speechSynthesis.addEventListener('voiceschanged', finish, { once: true })
  setTimeout(finish, 1500)
})

/** Reads sentence by sentence, because browsers cut off long speech. False if there is no voice for it. */
export async function readAloud(text: string, onEnd: () => void): Promise<boolean> {
  const language = languageOf(text)
  const voice = (await voices()).find((item) => item.lang.toLowerCase().startsWith(language))
  if (!voice && language !== 'en') return false
  const parts = text.split(/(?<=[.!?।])\s+|\n+/).filter((part) => /[\p{L}\p{N}]/u.test(part))
  if (!parts.length) onEnd()
  parts.forEach((part, index) => {
    const speech = new SpeechSynthesisUtterance(part)
    speech.lang = voice?.lang ?? `${language}-IN`
    if (voice) speech.voice = voice
    speech.onerror = onEnd
    if (index === parts.length - 1) speech.onend = onEnd
    speechSynthesis.speak(speech)
  })
  return true
}
