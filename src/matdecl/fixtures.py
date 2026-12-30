"""Bundled Clean-Room Synthetic Material Declaration Fixtures (IPC-1752A, IPC-1752B, IEC 62474)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DemoXmlFixture:
    id: str
    file_name: str
    label: str
    standard_badge: str
    summary: str
    xml: str


DEMO_XML_FIXTURES: tuple[DemoXmlFixture, ...] = (
    DemoXmlFixture(
        id="ipc1752a-resistor",
        file_name="HVRC-2512-1M0F_IPC1752A_ClassD.xml",
        label="IPC-1752A Class D — HV Thick-Film Resistor (Lead 7(c)-I Exemption)",
        standard_badge="IPC-1752A Class D",
        summary=(
            "Contains PbO (1317-36-8) in resistive glass glaze with RoHS Annex III 7(c)-I "
            "exemption + B2O3 trace"
        ),
        xml="""<?xml version="1.0" encoding="UTF-8"?>
<MainDeclaration xmlns="http://www.ipc.org/3001" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" version="1.1">
  <BusinessInfo mode="Distribute">
    <Response date="2026-11-18" fieldLock="false">
      <SupplyCompany name="Kestrel Passive Components Corp.">
        <CompanyID authority="DUNS" identity="048291736"/>
      </SupplyCompany>
      <Contact name="Compliance Engineering Desk">
        <Email address="compliance@kestrel-passives.example"/>
      </Contact>
    </Response>
    <DeclarationInfo rohsStatement="Compliant with Exemption 7(c)-I" reachStatement="No Article SVHC &gt; 0.1% w/w" effectiveDate="2026-11-18"/>
  </BusinessInfo>
  <Product unitType="Each">
    <ProductID itemNumber="HVRC-2512-1M0F" itemName="High-Voltage Thick Film Chip Resistor 2512 1M Ohm 1%" version="Rev.D" manufacturingSite="Kaohsiung Plant 2">
      <Amount UOM="mg" value="58.50"/>
    </ProductID>
    <HomogeneousMaterialList>
      <HomogeneousMaterial name="Alumina Ceramic Substrate">
        <Amount UOM="mg" value="49.20"/>
        <SubstanceCategoryList>
          <SubstanceCategory name="Ceramic Oxides">
            <Substance name="Aluminum Oxide (Al2O3)">
              <SubstanceID authority="CAS" identity="1344-28-1"/>
              <Amount UOM="mg" value="47.23"/>
            </Substance>
            <Substance name="Silicon Dioxide">
              <SubstanceID authority="CAS" identity="7631-86-9"/>
              <Amount UOM="mg" value="1.97"/>
            </Substance>
          </SubstanceCategory>
        </SubstanceCategoryList>
      </HomogeneousMaterial>
      <HomogeneousMaterial name="Thick-Film Resistive Glass Glaze">
        <Amount UOM="mg" value="1.30"/>
        <SubstanceCategoryList>
          <SubstanceCategory name="Lead/Lead Compounds">
            <SubstanceCatExemptionList>
              <Exemption identity="7(c)-I" description="Lead in glass or ceramic other than dielectric ceramic in capacitors"/>
            </SubstanceCatExemptionList>
            <Substance name="Lead Monoxide (PbO) in Glass Matrix">
              <SubstanceID authority="CAS" identity="1317-36-8"/>
              <Amount UOM="mg" value="0.0416"/>
            </Substance>
          </SubstanceCategory>
          <SubstanceCategory name="Borosilicate Glass Modifiers">
            <Substance name="Diboron Trioxide (B2O3)">
              <SubstanceID authority="CAS" identity="1303-86-2"/>
              <Amount UOM="mg" value="0.0130"/>
            </Substance>
            <Substance name="Ruthenium Dioxide">
              <SubstanceID authority="CAS" identity="12036-10-1"/>
              <Amount UOM="mg" value="0.2454"/>
            </Substance>
            <Substance name="Silicon Dioxide">
              <SubstanceID authority="CAS" identity="7631-86-9"/>
              <Amount UOM="mg" value="1.0000"/>
            </Substance>
          </SubstanceCategory>
        </SubstanceCategoryList>
      </HomogeneousMaterial>
      <HomogeneousMaterial name="Inner &amp; Outer Termination Plating">
        <Amount UOM="mg" value="8.00"/>
        <SubstanceCategoryList>
          <SubstanceCategory name="Metals">
            <Substance name="Silver">
              <SubstanceID authority="CAS" identity="7440-22-4"/>
              <Amount UOM="mg" value="2.40"/>
            </Substance>
            <Substance name="Nickel">
              <SubstanceID authority="CAS" identity="7440-02-0"/>
              <Amount UOM="mg" value="2.10"/>
            </Substance>
            <Substance name="Tin (Pure Matte)">
              <SubstanceID authority="CAS" identity="7440-31-5"/>
              <Amount UOM="mg" value="3.50"/>
            </Substance>
          </SubstanceCategory>
        </SubstanceCategoryList>
      </HomogeneousMaterial>
    </HomogeneousMaterialList>
  </Product>
</MainDeclaration>
""",
    ),
    DemoXmlFixture(
        id="ipc1752b-connector",
        file_name="PWR-HD40-12P_IPC1752B_SVHC.xml",
        label="IPC-1752B Class D — Industrial Power Connector (REACH SVHC >1,000 ppm + PFAS)",
        standard_badge="IPC-1752B + SCIP",
        summary=(
            "Flags REACH SVHC Art. 33 >0.1% w/w (Lead 6(c) in brass + Nov 2025 DBDPE FR) + "
            "PTFE PFAS watchlist"
        ),
        xml="""<?xml version="1.0" encoding="UTF-8"?>
<MainDeclaration version="3.0" xmlns="https://webstds.ipc.org/175x/1752B/1752B">
  <BusinessInfo mode="Distribute">
    <Response date="2026-12-10" fieldLock="false">
      <SupplyCompany name="Nordic Interconnect Systems GmbH">
        <CompanyID authority="DUNS" identity="319405821"/>
      </SupplyCompany>
      <Contact name="Product Environmental Stewardship">
        <Email address="stewardship@nordic-interconnect.example"/>
      </Contact>
    </Response>
    <DeclarationInfo rohsStatement="Compliant with Exemption 6(c)" reachStatement="Contains SVHC &gt; 0.1% w/w (Lead, DBDPE)" effectiveDate="2026-12-10"/>
  </BusinessInfo>
  <IPC-1752B>
    <Sectional name="ClassD">
      <Product unitType="Each">
        <ProductID itemNumber="PWR-HD40-12P" itemName="Industrial 40A 12-Pin Power Header Connector" version="2.4" manufacturingSite="Stuttgart Fab A">
          <Amount UOM="g" value="10.00"/>
        </ProductID>
        <ArticleCategoryList>
          <ArticleCategory authority="ECHA" identity="8536 69 90" name="Electrical plugs and sockets"/>
        </ArticleCategoryList>
        <SafeUseList>
          <SafeUse instruction="Avoid skin contact with machined brass pins during rework; recycle via certified WEEE stream."/>
        </SafeUseList>
        <HomogeneousMaterialList>
          <HomogeneousMaterial name="C36000 Free-Machining Brass Contact Pins">
            <Amount UOM="g" value="4.20"/>
            <Substance name="Copper">
              <SubstanceID authority="CAS" identity="7440-50-8"/>
              <Amount UOM="g" value="2.583"/>
            </Substance>
            <Substance name="Zinc">
              <SubstanceID authority="CAS" identity="7440-66-6"/>
              <Amount UOM="g" value="1.491"/>
            </Substance>
            <Substance name="Lead">
              <SubstanceID authority="CAS" identity="7439-92-1"/>
              <Amount UOM="mg" value="126"/>
              <SubstanceExemption identity="6(c)" authority="EU_RoHS"/>
            </Substance>
          </HomogeneousMaterial>
          <HomogeneousMaterial name="PBT-GF30 Flame-Retardant Housing">
            <Amount UOM="g" value="5.00"/>
            <Substance name="Polybutylene Terephthalate (PBT)">
              <SubstanceID authority="CAS" identity="26062-94-2"/>
              <Amount UOM="g" value="3.05"/>
            </Substance>
            <Substance name="Glass Fiber">
              <SubstanceID authority="CAS" identity="65997-17-3"/>
              <Amount UOM="g" value="1.50"/>
            </Substance>
            <Substance name="1,1'-(ethane-1,2-diyl)bis[pentabromobenzene] (DBDPE)">
              <SubstanceID authority="CAS" identity="84852-53-9"/>
              <Amount UOM="mg" value="450"/>
            </Substance>
          </HomogeneousMaterial>
          <HomogeneousMaterial name="PTFE Environmental Rear Seal">
            <Amount UOM="g" value="0.80"/>
            <Substance name="Polytetrafluoroethylene (PTFE)">
              <SubstanceID authority="CAS" identity="9002-84-0"/>
              <Amount UOM="mg" value="780"/>
            </Substance>
            <Substance name="Carbon Black Pigment">
              <SubstanceID authority="CAS" identity="1333-86-4"/>
              <Amount UOM="mg" value="20"/>
            </Substance>
          </HomogeneousMaterial>
        </HomogeneousMaterialList>
      </Product>
    </Sectional>
  </IPC-1752B>
</MainDeclaration>
""",
    ),
    DemoXmlFixture(
        id="iec62474-mlcc",
        file_name="CGA3E2X7R1H104K_IEC62474.xml",
        label="IEC 62474 Composition — Automotive MLCC Capacitor (100% Clean)",
        standard_badge="IEC 62474",
        summary="RoHS 3 Compliant (0 exemptions), 0 REACH SVHCs, 0 EU PFAS — clean reference component",
        xml="""<?xml version="1.0" encoding="UTF-8"?>
<IEC62474Declaration xmlns="http://std.iec.ch/iec62474" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" version="08.10">
  <DocumentInfo>
    <DocId>IEC-2026-44109</DocId>
    <Date>2026-12-01</Date>
    <Mode>Distribute</Mode>
    <Responder>
      <CompanyName>Aoba Ceramics &amp; Capacitors Ltd.</CompanyName>
      <CompanyId authority="DUNS">690412885</CompanyId>
    </Responder>
  </DocumentInfo>
  <DeclarationInfo rohsStatement="Compliant" reachStatement="No SVHC above 0.1 wt%" effectiveDate="2026-12-01"/>
  <CompositionDeclaration>
    <Product>
      <ProductName>Automotive MLCC Capacitor 0603 X7R 100nF 50V AEC-Q200</ProductName>
      <ProductItemNumber>CGA3E2X7R1H104K</ProductItemNumber>
      <Mass>4.20</Mass>
      <MassUnitOfMeasure>mg</MassUnitOfMeasure>
      <Material>
        <MaterialName>Barium Titanate Dielectric Body</MaterialName>
        <MaterialClassCode>M-011</MaterialClassCode>
        <Mass>3.15</Mass>
        <MassUnitOfMeasure>mg</MassUnitOfMeasure>
        <Substance>
          <SubstanceGroup>Ceramic Dielectric</SubstanceGroup>
          <SubstanceName>Barium Titanate</SubstanceName>
          <CASNumber>12047-27-7</CASNumber>
          <Mass>3.087</Mass>
          <MassUnitOfMeasure>mg</MassUnitOfMeasure>
          <MassPercent>98.00</MassPercent>
        </Substance>
        <Substance>
          <SubstanceGroup>Ceramic Dopant</SubstanceGroup>
          <SubstanceName>Magnesium Oxide</SubstanceName>
          <CASNumber>1309-48-4</CASNumber>
          <Mass>0.063</Mass>
          <MassUnitOfMeasure>mg</MassUnitOfMeasure>
          <MassPercent>2.00</MassPercent>
        </Substance>
      </Material>
      <Material>
        <MaterialName>Internal Base-Metal Electrodes</MaterialName>
        <MaterialClassCode>M-004</MaterialClassCode>
        <Mass>0.45</Mass>
        <MassUnitOfMeasure>mg</MassUnitOfMeasure>
        <Substance>
          <SubstanceGroup>Nickel/Nickel Compounds</SubstanceGroup>
          <SubstanceName>Nickel</SubstanceName>
          <CASNumber>7440-02-0</CASNumber>
          <Mass>0.45</Mass>
          <MassUnitOfMeasure>mg</MassUnitOfMeasure>
          <MassPercent>100.00</MassPercent>
        </Substance>
      </Material>
      <Material>
        <MaterialName>External Cu/Ni/Sn Terminations</MaterialName>
        <MaterialClassCode>M-003</MaterialClassCode>
        <Mass>0.60</Mass>
        <MassUnitOfMeasure>mg</MassUnitOfMeasure>
        <Substance>
          <SubstanceGroup>Copper Alloy</SubstanceGroup>
          <SubstanceName>Copper</SubstanceName>
          <CASNumber>7440-50-8</CASNumber>
          <Mass>0.36</Mass>
          <MassUnitOfMeasure>mg</MassUnitOfMeasure>
          <MassPercent>60.00</MassPercent>
        </Substance>
        <Substance>
          <SubstanceGroup>Barrier Layer</SubstanceGroup>
          <SubstanceName>Nickel</SubstanceName>
          <CASNumber>7440-02-0</CASNumber>
          <Mass>0.09</Mass>
          <MassUnitOfMeasure>mg</MassUnitOfMeasure>
          <MassPercent>15.00</MassPercent>
        </Substance>
        <Substance>
          <SubstanceGroup>Solderable Finish</SubstanceGroup>
          <SubstanceName>Tin</SubstanceName>
          <CASNumber>7440-31-5</CASNumber>
          <Mass>0.15</Mass>
          <MassUnitOfMeasure>mg</MassUnitOfMeasure>
          <MassPercent>25.00</MassPercent>
        </Substance>
      </Material>
    </Product>
  </CompositionDeclaration>
</IEC62474Declaration>
""",
    ),
)


SAMPLE_CUSTOM_RSL_CSV = """cas,name,list,threshold_ppm,notes
1309-64-4,Antimony Trioxide (Sb2O3),OEM Halogen-Free RSL,900,Internal OEM flame-retardant phase-out policy
7440-02-0,Nickel (Skin-Contact Watch),OEM Medical Watchlist,50000,Track for ISO 10993 / REACH Annex XVII skin contact
9002-84-0,Polytetrafluoroethylene (PTFE),OEM Zero-PFAS 2027,1000,Corporate PFAS-free hardware initiative
"""
